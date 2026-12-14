import { ImageUp, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from '../../components/ui';
import { decodeImage, startCamera } from './decode';

type CameraState = 'starting' | 'on' | 'off';

/**
 * The barcode reader of "Aggiungi" (PIANO.md §4.11): the back camera reads by itself (no
 * shutter), or a photo of the code (camera or gallery) when the camera is not available.
 * Calls `onCode` once with the first food code read; the camera stops when it unmounts.
 */
export function BarcodeScanner({ onCode, onCancel }: { onCode: (code: string) => void; onCancel: () => void }) {
  const { t } = useTranslation('barcode');
  const videoRef = useRef<HTMLVideoElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const onCodeRef = useRef(onCode);
  const read = useRef(false);
  const [camera, setCamera] = useState<CameraState>('starting');
  const [photo, setPhoto] = useState<'idle' | 'reading' | 'none'>('idle');

  useEffect(() => {
    onCodeRef.current = onCode;
  }, [onCode]);

  const found = (code: string) => {
    if (read.current) return;
    read.current = true;
    onCodeRef.current(code);
  };

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    let stop: (() => void) | null = null;
    let cancelled = false;
    startCamera(video, (code) => {
      if (read.current) return;
      read.current = true;
      onCodeRef.current(code);
    })
      .then((stopCamera) => {
        if (cancelled) stopCamera();
        else {
          stop = stopCamera;
          setCamera('on');
        }
      })
      .catch(() => {
        if (!cancelled) setCamera('off');
      });
    return () => {
      cancelled = true;
      stop?.();
    };
  }, []);

  const readPhoto = async (file: File | undefined) => {
    if (!file) return;
    setPhoto('reading');
    const code = await decodeImage(file);
    if (code) found(code);
    else setPhoto('none');
    if (fileRef.current) fileRef.current.value = '';
  };

  const status =
    photo === 'reading'
      ? t('readingPhoto')
      : photo === 'none'
        ? t('noCodeInPhoto')
        : t(camera === 'on' ? 'aim' : camera === 'starting' ? 'starting' : 'noCamera');

  return (
    <div className="flex flex-col gap-3">
      <div className="relative overflow-hidden rounded-2xl bg-muted">
        <video
          ref={videoRef}
          muted
          playsInline
          aria-label={t('preview')}
          className={camera === 'on' ? 'aspect-[4/3] w-full object-cover' : 'hidden'}
        />
        {camera === 'on' && (
          <span aria-hidden className="pointer-events-none absolute inset-x-8 top-1/2 h-0.5 bg-primary/80" />
        )}
      </div>
      <p role="status" className="text-sm text-muted-foreground">
        {status}
      </p>
      {/* Opened by the button below (camera or gallery on Android): not a control of its own. */}
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        hidden
        data-testid="barcode-photo-input"
        onChange={(event) => void readPhoto(event.target.files?.[0])}
      />
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" loading={photo === 'reading'} onClick={() => fileRef.current?.click()}>
          <ImageUp aria-hidden />
          {t('photo')}
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          <X aria-hidden />
          {t('manual')}
        </Button>
      </div>
    </div>
  );
}
