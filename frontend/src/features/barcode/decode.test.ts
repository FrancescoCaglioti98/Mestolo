import { afterEach, describe, expect, it, vi } from 'vitest';

import { decodeImage, normalizeBarcode } from './decode';

describe('normalizeBarcode (same rule as the server)', () => {
  it.each([
    ['2000320000016', '2000320000016'],
    [' 8001 2345 ', '80012345'],
    ['012345678905', '012345678905'],
    ['12345678901234', '12345678901234'],
  ])('keeps the food code %s', (text, code) => {
    expect(normalizeBarcode(text)).toBe(code);
  });

  it.each(['1234567', '123456789', 'https://example.com', '20003200000x6', ''])('ignores %s', (text) => {
    expect(normalizeBarcode(text)).toBeNull();
  });
});

describe('decodeImage with the native BarcodeDetector', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('returns the first food code and skips a QR code in the same photo', async () => {
    const formats: string[][] = [];
    class FakeDetector {
      constructor(options: { formats: string[] }) {
        formats.push(options.formats);
      }
      detect() {
        return Promise.resolve([{ rawValue: 'https://example.com' }, { rawValue: '2000320000016' }]);
      }
    }
    vi.stubGlobal('BarcodeDetector', FakeDetector);
    vi.stubGlobal('createImageBitmap', () => Promise.resolve({ close: () => undefined }));

    await expect(decodeImage(new Blob(['x'], { type: 'image/png' }))).resolves.toBe('2000320000016');
    expect(formats).toEqual([['ean_13', 'ean_8', 'upc_a', 'upc_e']]);
  });
});
