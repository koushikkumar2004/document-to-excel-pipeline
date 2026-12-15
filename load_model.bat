@echo off
REM Loads the model in LM Studio with the settings this pipeline needs:
REM   - context 8192: room for the instructions + a long invoice + the answer
REM   - parallel 1:   one request at a time gets the WHOLE context
REM                   (with 4, the requests share it and long answers get cut off)
REM   - gpu off:      this laptop runs on the CPU
REM Run it once after starting LM Studio, before run_invoiceai.bat.
REM Do not run it while an invoice is being processed.
lms unload qwen2.5-3b-instruct >nul 2>&1
lms load qwen2.5-3b-instruct --context-length 8192 --parallel 1 --gpu off --yes
lms ps
