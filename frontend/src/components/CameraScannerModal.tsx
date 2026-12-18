import React, { useEffect, useRef, useState, useCallback } from 'react';
import { Camera, X, RefreshCw, Sparkles, SwitchCamera, Zap } from 'lucide-react';
import { api, PrescriptionUploadResponse } from '../api/endpoints';

interface CameraScannerModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCaptureFile: (file: File) => void;
  onAutoScanDetected: (result: PrescriptionUploadResponse, previewDataUrl: string, file: File) => void;
}

export const CameraScannerModal: React.FC<CameraScannerModalProps> = ({
  isOpen,
  onClose,
  onCaptureFile,
  onAutoScanDetected,
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const scanInFlightRef = useRef(false);

  const [facingMode, setFacingMode] = useState<'environment' | 'user'>('environment');
  const [cameraReady, setCameraReady] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [autoScan, setAutoScan] = useState(false);
  const [scanStatus, setScanStatus] = useState<string>('Align prescription or medicine label inside the frame');
  const [capturing, setCapturing] = useState(false);

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraReady(false);
  }, []);

  const startCamera = useCallback(
    async (mode: 'environment' | 'user') => {
      stopStream();
      setCameraError(null);

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setCameraError(
          'Live camera access is unavailable in this browser context. Use HTTPS or localhost, or upload a photo from your device.'
        );
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: mode },
            width: { ideal: 1920 },
            height: { ideal: 1080 },
          },
          audio: false,
        });
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play();
        }
        setCameraReady(true);
      } catch (err: any) {
        if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError') {
          setCameraError('Camera permission was denied. Allow camera access in your browser address bar and retry.');
        } else if (err?.name === 'NotFoundError' || err?.name === 'DevicesNotFoundError') {
          setCameraError('No camera device was detected on this computer.');
        } else {
          setCameraError('Could not start camera stream. Close other apps using the camera and try again.');
        }
      }
    },
    [stopStream]
  );

  useEffect(() => {
    if (!isOpen) {
      setAutoScan(false);
      stopStream();
      return;
    }
    startCamera(facingMode);
    return () => stopStream();
  }, [isOpen, facingMode, startCamera, stopStream]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  const captureFrameAsFile = (): { file: File; dataUrl: string } | null => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.videoWidth === 0 || video.videoHeight === 0) {
      return null;
    }

    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;

    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL('image/jpeg', 0.92);

    // Convert base64 dataURL synchronously to a File
    const byteString = atob(dataUrl.split(',')[1]);
    const ab = new ArrayBuffer(byteString.length);
    const ia = new Uint8Array(ab);
    for (let i = 0; i < byteString.length; i++) {
      ia[i] = byteString.charCodeAt(i);
    }
    const blob = new Blob([ab], { type: 'image/jpeg' });
    const file = new File([blob], `camera-rx-${Date.now()}.jpg`, { type: 'image/jpeg' });
    return { file, dataUrl };
  };

  const handleManualCapture = () => {
    const captured = captureFrameAsFile();
    if (!captured) return;
    setCapturing(true);
    stopStream();
    onClose();
    onCaptureFile(captured.file);
    setCapturing(false);
  };

  // Real-time continuous frame scanning loop when Auto-Scan is enabled
  useEffect(() => {
    if (!isOpen || !autoScan || !cameraReady) return;

    const timer = window.setInterval(async () => {
      if (scanInFlightRef.current) return;
      const captured = captureFrameAsFile();
      if (!captured) return;

      scanInFlightRef.current = true;
      setScanStatus('Scanning live frame with OCR...');

      try {
        const formData = new FormData();
        formData.append('file', captured.file);
        const res = await api.uploadPrescription(formData);
        const found = res.data?.extracted_medicines || [];

        if (found.length > 0) {
          setAutoScan(false);
          stopStream();
          onAutoScanDetected(res.data, captured.dataUrl, captured.file);
          return;
        }
        setScanStatus(
          res.data?.raw_text?.trim()
            ? 'Text seen, holding for medicine name match...'
            : 'No text detected yet — move closer or improve lighting'
        );
      } catch {
        setScanStatus('Waiting for OCR server connection...');
      } finally {
        scanInFlightRef.current = false;
      }
    }, 1800);

    return () => {
      window.clearInterval(timer);
      scanInFlightRef.current = false;
    };
  }, [isOpen, autoScan, cameraReady, onAutoScanDetected, stopStream]);

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9999,
        backgroundColor: 'rgba(15, 23, 42, 0.75)',
        backdropFilter: 'blur(6px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '1rem',
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: '#ffffff',
          borderRadius: '16px',
          width: '100%',
          maxWidth: '680px',
          overflow: 'hidden',
          boxShadow: '0 24px 48px rgba(15, 23, 42, 0.35)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          style={{
            padding: '1rem 1.25rem',
            borderBottom: '1px solid #e2e8f0',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <div
              style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                background: '#e0f2fe',
                color: '#0284c7',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Camera size={20} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '1.05rem', fontWeight: 800, color: '#0f172a' }}>
                Live Camera Prescription Scanner
              </h3>
              <p style={{ margin: 0, fontSize: '0.78rem', color: '#64748b' }}>
                Capture a snapshot or enable Auto-Scan to detect medicines in real time
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            style={{
              background: '#f1f5f9',
              border: 'none',
              borderRadius: '8px',
              width: '32px',
              height: '32px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#475569',
              cursor: 'pointer',
            }}
            title="Close camera"
          >
            <X size={18} />
          </button>
        </div>

        {/* Video Viewport */}
        <div style={{ position: 'relative', background: '#0f172a', minHeight: '320px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          {cameraError ? (
            <div style={{ padding: '2rem', textAlign: 'center', color: '#fecaca', maxWidth: '460px' }}>
              <p style={{ fontWeight: 600, marginBottom: '1rem', lineHeight: 1.5 }}>{cameraError}</p>
              <button
                type="button"
                onClick={() => startCamera(facingMode)}
                className="btn-primary"
                style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}
              >
                <RefreshCw size={15} /> Retry Camera
              </button>
            </div>
          ) : (
            <>
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                style={{
                  width: '100%',
                  maxHeight: '420px',
                  objectFit: 'cover',
                  display: 'block',
                }}
              />
              {/* Framing Guide Box */}
              <div
                style={{
                  position: 'absolute',
                  inset: '12% 10%',
                  border: autoScan ? '2px solid #10b981' : '2px dashed rgba(255,255,255,0.75)',
                  borderRadius: '12px',
                  pointerEvents: 'none',
                  boxShadow: '0 0 0 9999px rgba(15, 23, 42, 0.25)',
                }}
              />
              {/* Live Status Pill */}
              <div
                style={{
                  position: 'absolute',
                  bottom: '0.85rem',
                  left: '50%',
                  transform: 'translateX(-50%)',
                  background: 'rgba(15, 23, 42, 0.8)',
                  color: '#f8fafc',
                  padding: '0.35rem 0.85rem',
                  borderRadius: '9999px',
                  fontSize: '0.78rem',
                  fontWeight: 600,
                  whiteSpace: 'nowrap',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                }}
              >
                {autoScan && <Sparkles size={13} style={{ color: '#34d399' }} />}
                {cameraReady ? scanStatus : 'Starting camera...'}
              </div>
            </>
          )}
          <canvas ref={canvasRef} style={{ display: 'none' }} />
        </div>

        {/* Footer Controls */}
        <div
          style={{
            padding: '1rem 1.25rem',
            background: '#f8fafc',
            borderTop: '1px solid #e2e8f0',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '0.75rem',
          }}
        >
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button
              type="button"
              onClick={() => setFacingMode((m) => (m === 'environment' ? 'user' : 'environment'))}
              className="btn-secondary"
              style={{ fontSize: '0.82rem', display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}
            >
              <SwitchCamera size={15} /> Flip Camera
            </button>

            <button
              type="button"
              onClick={() => setAutoScan((v) => !v)}
              disabled={!cameraReady || Boolean(cameraError)}
              className="btn-secondary"
              style={{
                fontSize: '0.82rem',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '0.35rem',
                background: autoScan ? '#ecfdf5' : undefined,
                borderColor: autoScan ? '#10b981' : undefined,
                color: autoScan ? '#047857' : undefined,
              }}
            >
              <Zap size={15} /> {autoScan ? 'Auto-Scan ON' : 'Auto-Scan Live'}
            </button>
          </div>

          <button
            type="button"
            onClick={handleManualCapture}
            disabled={!cameraReady || capturing || Boolean(cameraError)}
            className="btn-primary"
            style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem' }}
          >
            <Camera size={16} /> Capture & Scan Prescription
          </button>
        </div>
      </div>
    </div>
  );
};
