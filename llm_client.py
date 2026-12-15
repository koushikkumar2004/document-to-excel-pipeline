"""One client for every OpenAI-compatible chat server the pipeline can use.

Two providers are supported, chosen with LLM_PROVIDER:

    freellmapi   FreeLLMAPI, a router on this computer that forwards the
                 request to free CLOUD providers. Invoice text leaves the machine.
    lm_studio    LM Studio with a local Qwen model (the original setup, kept as
                 the rollback path). Invoice text stays on the machine.

Where a setting comes from, first match wins:
    1. a real environment variable
    2. the .env file next to this module (git-ignored; copy .env.example)
    3. config.ini
    4. the default below

The API key is never logged, never put in an error message and never written
to an output file.
"""

import os
import re
import time
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
PROVIDERS = {"freellmapi": "FreeLLMAPI", "lm_studio": "LM Studio"}

# Final outcome of a document (or of one request, when raised as LLMError).
SUCCESS = "SUCCESS"
PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
FAILED = "FAILED"
TIMEOUT = "TIMEOUT"
RATE_LIMITED = "RATE_LIMITED"
INVALID_RESPONSE = "INVALID_RESPONSE"

RETRYABLE_HTTP = {408, 409, 425, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """A request that failed for good. `status` is one of the outcomes above."""

    def __init__(self, message, status=FAILED):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------
# Settings
# ------------------------------------------------------------------

def read_env_file(path):
    """Read KEY=value lines. Enough for this project; no extra package needed."""
    values = {}
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        values[key.strip()] = value
    return values


@dataclass
class Settings:
    provider: str
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)  # repr=False: never printed
    fallback_model: str = ""
    timeout: float = 20.0          # one request, seconds
    deadline: float = 0.0          # whole document, seconds; 0 = no deadline
    max_retries: int = 0           # extra tries after a transport failure
    temperature: float = 0.0
    max_tokens: int = 4096
    json_mode: bool = False
    reasoning_effort: str = ""
    prompt: str = "full"           # full | concise
    batch_pages: int = 1           # most pages in one request
    batch_chars: int = 0           # most characters in one request; 0 = only count pages
    concurrency: int = 1           # requests in flight for one document

    @property
    def label(self):
        return PROVIDERS[self.provider]

    @property
    def is_local(self):
        """True when the document text stays on this computer."""
        return self.provider == "lm_studio"


def load_settings(config, env=None, env_file=BASE_DIR / ".env"):
    """Build Settings from environment, .env and a ConfigParser."""
    env = os.environ if env is None else env
    env_values = read_env_file(env_file) if env_file else {}

    def get(name, default, section=None, key=None):
        for source in (env, env_values):
            if str(source.get(name, "")).strip():
                return str(source[name]).strip()
        if section and config.has_option(section, key) and config.get(section, key, raw=True).strip():
            return config.get(section, key, raw=True).strip()
        return default

    def number(name, default, section=None, key=None, kind=float, minimum=0):
        text = get(name, default, section, key)
        try:
            value = kind(text)
        except (TypeError, ValueError):
            raise RuntimeError(f"{name} must be a number, not {text!r}")
        if value < minimum:
            raise RuntimeError(f"{name} must be at least {minimum}")
        return value

    provider = get("LLM_PROVIDER", "lm_studio", "llm", "provider").lower().replace("-", "_")
    if provider not in PROVIDERS:
        raise RuntimeError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}, not {provider!r}")

    if provider == "lm_studio":
        # The original behaviour, unchanged: same config.ini section, one page
        # and one request at a time, full prompt, no overall deadline.
        s = "lm_studio"
        model = get("LM_STUDIO_MODEL", "", s, "model")
        if not model:
            raise RuntimeError("Missing [lm_studio] model in config.ini")
        return Settings(
            provider=provider,
            base_url=get("LM_STUDIO_BASE_URL", "http://localhost:1234/v1", s, "base_url").rstrip("/"),
            model=model,
            api_key=get("LM_STUDIO_API_KEY", "", s, "token"),
            timeout=number("LM_STUDIO_TIMEOUT_SECONDS", 600, s, "timeout_seconds", minimum=1),
            temperature=number("LM_STUDIO_TEMPERATURE", 0, s, "temperature"),
            max_tokens=number("LM_STUDIO_MAX_OUTPUT_TOKENS", 4096, s, "max_output_tokens", int, 1),
            batch_pages=number("LM_STUDIO_BATCH_PAGES", 1, "pipeline", "batch_size", int, 1),
        )

    s = "freellmapi"
    api_key = get("FREE_LLM_API_KEY", "")  # environment or .env only, never config.ini
    if not api_key or api_key.startswith("your_"):
        raise RuntimeError(
            "FREE_LLM_API_KEY is not set. Copy .env.example to .env and paste the unified key "
            "from the FreeLLMAPI dashboard, or set LLM_PROVIDER=lm_studio to use LM Studio."
        )
    prompt = get("LLM_PROMPT", "concise", s, "prompt").lower()
    if prompt not in ("full", "concise"):
        raise RuntimeError(f"LLM_PROMPT must be full or concise, not {prompt!r}")
    return Settings(
        provider=provider,
        base_url=get("FREE_LLM_API_BASE_URL", "http://localhost:3001/v1", s, "base_url").rstrip("/"),
        model=get("FREE_LLM_MODEL", "auto", s, "model"),
        api_key=api_key,
        fallback_model=get("FREE_LLM_FALLBACK_MODEL", "", s, "fallback_model"),
        timeout=number("LLM_TIMEOUT_SECONDS", 20, s, "timeout_seconds", minimum=1),
        deadline=number("LLM_DEADLINE_SECONDS", 20, s, "deadline_seconds"),
        max_retries=number("LLM_MAX_RETRIES", 2, s, "max_retries", int),
        temperature=number("LLM_TEMPERATURE", 0, s, "temperature"),
        max_tokens=number("LLM_MAX_OUTPUT_TOKENS", 4096, s, "max_output_tokens", int, 1),
        json_mode=get("LLM_JSON_MODE", "true", s, "json_mode").lower() in ("1", "true", "yes", "on"),
        reasoning_effort=get("LLM_REASONING_EFFORT", "", s, "reasoning_effort"),
        prompt=prompt,
        batch_pages=number("LLM_BATCH_PAGES", 4, s, "batch_pages", int, 1),
        batch_chars=number("LLM_BATCH_CHARS", 6000, s, "batch_chars", int),
        concurrency=number("LLM_CONCURRENCY", 3, s, "concurrency", int, 1),
    )


# ------------------------------------------------------------------
# Client
# ------------------------------------------------------------------

def retry_after_seconds(value):
    """Seconds in a Retry-After header (a number or an HTTP date), or None."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


class LLMClient:
    """Sends chat requests; keeps one HTTP connection pool open between them."""

    def __init__(self, settings):
        self.settings = settings
        self.session = requests.Session()
        self.json_mode = settings.json_mode
        self._deadline_at = None

    # -- time budget ------------------------------------------------

    def start_deadline(self, started=None):
        """Start the per-document time budget (time.monotonic() clock)."""
        if self.settings.deadline > 0:
            self._deadline_at = (started if started is not None else time.monotonic()) + self.settings.deadline
        else:
            self._deadline_at = None

    def remaining(self):
        """Seconds left for this document; infinity when there is no deadline."""
        if self._deadline_at is None:
            return float("inf")
        return self._deadline_at - time.monotonic()

    # -- requests ---------------------------------------------------

    def chat(self, messages, max_tokens=None, log=lambda message: None):
        """Return the server's JSON answer, with routing facts under "_routing".

        Retries connection errors, timeouts, 429 and 5xx up to max_retries
        times, but never past the document's deadline.
        """
        s = self.settings
        error = None
        failures = []
        for attempt in range(s.max_retries + 1):
            if self.remaining() <= 0:
                raise LLMError(self._deadline_message(error), TIMEOUT)
            model = s.fallback_model if attempt and s.fallback_model else s.model
            started = time.monotonic()
            try:
                answer = self._send(messages, model, max_tokens or s.max_tokens)
                answer["_routing"].update(
                    requested_model=model, client_retries=attempt, client_failures=failures)
                return answer
            except _Retryable as exc:
                error = exc
                failures.append({"model": model, "status": exc.status,
                                 "seconds": round(time.monotonic() - started, 3)})
            if attempt == s.max_retries:
                break
            wait = error.retry_after if error.retry_after is not None else 0.5 * 2 ** attempt
            if s.fallback_model and s.fallback_model != model:
                wait = 0  # another model has its own limits: no reason to wait
            if wait >= self.remaining():
                # Waiting would use up the whole budget: say so now instead.
                break
            log(f"  {error} Retrying in {wait:.1f}s...")
            time.sleep(wait)
        raise LLMError(str(error), error.status)

    def _deadline_message(self, error):
        message = f"{self.settings.label} timed out: the {self.settings.deadline:g} second document deadline was reached."
        return f"{message} Last error: {error}" if error else message

    def _send(self, messages, model, max_tokens):
        s = self.settings
        headers = {"Content-Type": "application/json"}
        if s.api_key:
            headers["Authorization"] = f"Bearer {s.api_key}"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": s.temperature,
            "max_tokens": max_tokens,
        }
        if s.provider == "freellmapi":
            # Always a real extraction, never a stored answer from the router.
            headers["X-FreeLLM-Cache"] = "off"
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        if s.reasoning_effort:
            payload["reasoning_effort"] = s.reasoning_effort

        limit = min(s.timeout, self.remaining())
        stop_at = time.monotonic() + limit
        try:
            # requests' own timeout restarts with every byte received, so the
            # body is read in pieces and the total time is checked here.
            with self.session.post(
                s.base_url + "/chat/completions", headers=headers, json=payload,
                timeout=(min(15, max(0.1, limit)), max(0.1, limit)), stream=True,
            ) as response:
                body = bytearray()
                for chunk in response.iter_content(65536):
                    body.extend(chunk)
                    if time.monotonic() > stop_at:
                        raise requests.exceptions.ReadTimeout()
                response._content = bytes(body)
        except requests.exceptions.Timeout:
            raise _Retryable(f"{s.label} timed out after {limit:.0f} seconds.", TIMEOUT)
        except requests.exceptions.ConnectionError as exc:
            if "timed out" in str(exc).lower():  # a stalled body read ends up here
                raise _Retryable(f"{s.label} timed out after {limit:.0f} seconds.", TIMEOUT)
            raise _Retryable(
                f"Cannot connect to {s.label} at {s.base_url}. Check that the local server is running.", FAILED)
        except requests.exceptions.RequestException as exc:
            raise LLMError(f"{s.label} request failed: {type(exc).__name__}", FAILED)

        return self._read(response, messages, model, max_tokens)

    def _read(self, response, messages, model, max_tokens):
        s = self.settings
        code = response.status_code
        if code == 200:
            try:
                answer = response.json()
            except ValueError:
                answer = None
            if not isinstance(answer, dict):
                raise _Retryable(f"{s.label} returned invalid HTTP JSON.", INVALID_RESPONSE)
            answer["_routing"] = self._routing(response)
            return answer

        detail = self._safe_detail(response)
        if code in (401, 403):
            raise LLMError(f"HTTP {code}: {s.label} rejected the API key or token. {detail}")
        if code == 400 and self.json_mode and re.search(r"response_format|json", detail, re.I):
            # Not every provider supports JSON mode; the prompt asks for JSON anyway.
            self.json_mode = False
            return self._send(messages, model, max_tokens)
        if code == 429:
            raise _Retryable(f"{s.label} HTTP 429: rate limit reached. {detail}", RATE_LIMITED,
                             retry_after_seconds(response.headers.get("Retry-After")))
        message = f"{s.label} HTTP {code}: {detail}"
        if code in RETRYABLE_HTTP:
            raise _Retryable(message, FAILED, retry_after_seconds(response.headers.get("Retry-After")))
        raise LLMError(message)

    def _safe_detail(self, response):
        """The server's error text, shortened and with any key removed."""
        text = response.text
        try:
            error = response.json().get("error", text)
            text = error.get("message", text) if isinstance(error, dict) else error
        except (ValueError, AttributeError):
            pass
        text = str(text)
        if self.settings.api_key:
            text = text.replace(self.settings.api_key, "[key]")
        text = re.sub(r"(?i)\b(?:freellmapi|sk|gsk|csk|AIza)[-_A-Za-z0-9]{12,}", "[key]", text)
        return text[:1000 if self.settings.is_local else 300]

    @staticmethod
    def _routing(response):
        headers = response.headers
        via = requests.utils.unquote(headers.get("X-Routed-Via", ""))
        platform, _, model = via.partition("/")
        try:
            attempts = int(headers.get("X-Fallback-Attempts", 0))
        except ValueError:
            attempts = 0
        return {
            "routed_via": via or None,
            "provider": platform or None,
            "model": model or None,
            "router_fallbacks": attempts,
            "router_fallback_trail": headers.get("X-Fallback-Trail"),
        }


class _Retryable(Exception):
    """A failure that may go away: the caller decides whether there is time."""

    def __init__(self, message, status, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
