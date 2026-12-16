import { Camera, LoaderCircle, TriangleAlert, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

/** True when the browser allows camera access (https or localhost only). */
export const cameraSupported = () => !!navigator.mediaDevices?.getUserMedia

function cameraMessage(err: unknown) {
  const name = (err as DOMException)?.name
  if (name === 'NotAllowedError') return 'Camera access was blocked. Allow it in the browser’s address bar, then try again.'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No camera was found on this device.'
  if (name === 'NotReadableError') return 'The camera is being used by another app.'
  return 'The camera could not be started.'
}

/** Live camera picture with a capture button. The photo goes to `onCapture` as a JPG file. */
export default function CameraCapture({ onCapture, onClose }: { onCapture: (file: File) => void; onClose: () => void }) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let stream: MediaStream | null = null
    let closed = false
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 2560 }, height: { ideal: 1440 } } })
      .then((s) => {
        if (closed) return s.getTracks().forEach((t) => t.stop())
        stream = s
        if (videoRef.current) videoRef.current.srcObject = s
      })
      .catch((err) => !closed && setError(cameraMessage(err)))
    return () => {
      closed = true
      stream?.getTracks().forEach((t) => t.stop()) // switches the camera light off
    }
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  function capture() {
    const video = videoRef.current
    if (!video?.videoWidth) return
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d')?.drawImage(video, 0, 0)
    canvas.toBlob(
      (blob) => {
        if (!blob) return setError('The photo could not be taken. Try again.')
        const stamp = new Date().toISOString().slice(0, 19).replace(/[T:]/g, '-')
        onCapture(new File([blob], `scan-${stamp}.jpg`, { type: 'image/jpeg' }))
      },
      'image/jpeg',
      0.92,
    )
  }

  return (
    <div role="dialog" aria-modal="true" aria-label="Scan invoice with camera" className="rounded-3xl border border-line bg-white p-4">
      <div className="flex items-center justify-between">
        <p className="text-sm font-semibold">Fill the frame with the invoice and hold still</p>
        <button type="button" onClick={onClose} aria-label="Close camera" className="grid h-8 w-8 place-items-center rounded-full text-muted transition hover:bg-canvas">
          <X className="h-4 w-4" />
        </button>
      </div>
      {error ? (
        <p role="alert" className="mt-3 flex items-center gap-2 rounded-2xl bg-coral-soft px-4 py-3 text-left text-sm text-coral-dark">
          <TriangleAlert className="h-4 w-4 shrink-0" /> {error}
        </p>
      ) : (
        <>
          <div className="relative mt-3 overflow-hidden rounded-2xl bg-ink/90">
            <video ref={videoRef} autoPlay playsInline muted onLoadedMetadata={() => setReady(true)} className="max-h-[60vh] min-h-40 w-full object-contain" />
            {!ready && <LoaderCircle className="absolute inset-0 m-auto h-8 w-8 animate-spin text-white" />}
          </div>
          <button type="button" className="btn-primary mt-3 w-full py-3" disabled={!ready} onClick={capture}>
            <Camera className="h-4 w-4" /> Take photo
          </button>
        </>
      )}
    </div>
  )
}
