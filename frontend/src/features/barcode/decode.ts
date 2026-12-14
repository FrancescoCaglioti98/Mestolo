/**
 * Reading a barcode on the phone (T32, PIANO.md §4.11): from the camera or from a photo.
 *
 * - The browser's `BarcodeDetector` (Chrome on Android, D7) when it exists;
 * - otherwise `@zxing/browser` (desktop browsers, Android without the native detector,
 *   the Playwright Chromium of the E2E tests), loaded only when needed (lazy import:
 *   it is not in the bundle of the other pages).
 *
 * Only food codes are kept (`normalizeBarcode`: digits, EAN-8/UPC-A/EAN-13/GTIN-14,
 * the same rule as the server): a QR code in the frame is ignored.
 */

/** Lengths of the codes on food packages (same as `BARCODE_LENGTHS` of the server). */
const BARCODE_LENGTHS = new Set([8, 12, 13, 14]);
/** Formats asked to the readers: the ones of food packages. */
const NATIVE_FORMATS = ['ean_13', 'ean_8', 'upc_a', 'upc_e'];
/** How often the native detector looks at the video (ms). */
const SCAN_INTERVAL_MS = 250;

/** The code without spaces if it is a food barcode, else `null`. */
export function normalizeBarcode(text: string): string | null {
  const code = text.replace(/\s+/g, '');
  return /^\d+$/.test(code) && BARCODE_LENGTHS.has(code.length) ? code : null;
}

interface DetectedBarcode {
  rawValue: string;
}
interface NativeDetector {
  detect(source: ImageBitmapSource): Promise<DetectedBarcode[]>;
}
type NativeDetectorClass = new (options: { formats: string[] }) => NativeDetector;

function nativeDetector(): NativeDetector | null {
  const Detector = (globalThis as { BarcodeDetector?: NativeDetectorClass }).BarcodeDetector;
  if (!Detector) return null;
  try {
    return new Detector({ formats: NATIVE_FORMATS });
  } catch {
    return null; // formats not supported on this device: use the fallback
  }
}

function firstCode(found: readonly { rawValue?: string; text?: string }[]): string | null {
  for (const item of found) {
    const code = normalizeBarcode(item.rawValue ?? item.text ?? '');
    if (code) return code;
  }
  return null;
}

async function zxingReader() {
  const [{ BrowserMultiFormatReader }, { BarcodeFormat, DecodeHintType }] = await Promise.all([
    import('@zxing/browser'),
    import('@zxing/library'),
  ]);
  const hints = new Map<unknown, unknown>([
    [
      DecodeHintType.POSSIBLE_FORMATS,
      [BarcodeFormat.EAN_13, BarcodeFormat.EAN_8, BarcodeFormat.UPC_A, BarcodeFormat.UPC_E],
    ],
    [DecodeHintType.TRY_HARDER, true],
  ]);
  return new BrowserMultiFormatReader(hints as Map<never, unknown>);
}

/** The code in a photo (a file from the camera or the gallery), or `null` if none is found. */
export async function decodeImage(image: Blob): Promise<string | null> {
  const native = nativeDetector();
  if (native) {
    try {
      const bitmap = await createImageBitmap(image);
      const found = await native.detect(bitmap);
      bitmap.close();
      const code = firstCode(found);
      if (code) return code;
    } catch {
      // unreadable for the native detector: try the fallback
    }
  }
  const url = URL.createObjectURL(image);
  try {
    const reader = await zxingReader();
    const result = await reader.decodeFromImageUrl(url);
    return firstCode([{ text: result.getText() }]);
  } catch {
    return null; // no code in the picture (or not an image)
  } finally {
    URL.revokeObjectURL(url);
  }
}

const CAMERA: MediaStreamConstraints = { video: { facingMode: 'environment' }, audio: false };

/**
 * Show the back camera in `video` and call `onCode` with every food code seen.
 * Resolves with the function that stops the camera; rejects if there is no camera or
 * the permission is denied (the caller offers a photo instead).
 */
export async function startCamera(video: HTMLVideoElement, onCode: (code: string) => void): Promise<() => void> {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error('no camera');
  const native = nativeDetector();
  if (!native) {
    const reader = await zxingReader();
    const controls = await reader.decodeFromConstraints(CAMERA, video, (result) => {
      const code = result ? firstCode([{ text: result.getText() }]) : null;
      if (code) onCode(code);
    });
    return () => controls.stop();
  }
  const stream = await navigator.mediaDevices.getUserMedia(CAMERA);
  video.srcObject = stream;
  await video.play().catch(() => undefined);
  let busy = false;
  const timer = window.setInterval(() => {
    if (busy || video.readyState < 2) return;
    busy = true;
    native
      .detect(video)
      .then((found) => {
        const code = firstCode(found);
        if (code) onCode(code);
      })
      .catch(() => undefined)
      .finally(() => {
        busy = false;
      });
  }, SCAN_INTERVAL_MS);
  return () => {
    window.clearInterval(timer);
    stream.getTracks().forEach((track) => track.stop());
    video.srcObject = null;
  };
}
