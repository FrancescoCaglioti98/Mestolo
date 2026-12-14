/**
 * Images for the E2E tests, generated in memory (no binary fixtures, no network):
 * `pngImage(width, height)` returns a valid PNG with a warm diagonal gradient, e.g.
 * for the photo of a recipe (`setInputFiles({ name, mimeType: 'image/png', buffer })`);
 * `ean13Png(code)` returns the photo of an EAN-13 barcode (T32).
 */
import { deflateSync } from 'node:zlib';

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(data: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of data) crc = CRC_TABLE[(crc ^ byte) & 0xff]! ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function chunk(type: string, data: Buffer): Buffer {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

/** A `width`×`height` RGB PNG (8 bit, no interlace) with a gradient. */
export function pngImage(width = 320, height = 180): Buffer {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8; // bit depth
  header[9] = 2; // colour type: RGB
  const rows: Buffer[] = [];
  for (let y = 0; y < height; y += 1) {
    const row = Buffer.alloc(1 + width * 3); // filter byte 0 + pixels
    for (let x = 0; x < width; x += 1) {
      const mix = (x / width + y / height) / 2;
      row[1 + x * 3] = Math.round(230 - 60 * mix);
      row[2 + x * 3] = Math.round(140 + 60 * (1 - mix));
      row[3 + x * 3] = Math.round(70 + 50 * mix);
    }
    rows.push(row);
  }
  const signature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  return Buffer.concat([
    signature,
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

// --- EAN-13 barcode (T32) ---------------------------------------------------------------

const EAN_L = ['0001101', '0011001', '0010011', '0111101', '0100011', '0110001', '0101111', '0111011', '0110111', '0001011'];
const EAN_G = ['0100111', '0110011', '0011011', '0100001', '0011101', '0111001', '0000101', '0010001', '0001001', '0010111'];
const EAN_R = ['1110010', '1100110', '1101100', '1000010', '1011100', '1001110', '1010000', '1000100', '1001000', '1110100'];
const EAN_PARITY = ['LLLLLL', 'LLGLGG', 'LLGGLG', 'LLGGGL', 'LGLLGG', 'LGGLLG', 'LGGGLL', 'LGLGLG', 'LGLGGL', 'LGGLGL'];

/** The 95 modules (`1` = black bar) of an EAN-13 code (13 digits, check digit included). */
export function ean13Modules(code: string): string {
  if (!/^\d{13}$/.test(code)) throw new Error(`not an EAN-13 code: ${code}`);
  const digits = [...code].map(Number);
  const check = (10 - (digits.slice(0, 12).reduce((sum, d, i) => sum + d * (i % 2 ? 3 : 1), 0) % 10)) % 10;
  if (check !== digits[12]) throw new Error(`wrong check digit in ${code} (expected ${check})`);
  const parity = EAN_PARITY[digits[0]!]!;
  const left = digits.slice(1, 7).map((d, i) => (parity[i] === 'L' ? EAN_L : EAN_G)[d]!).join('');
  const right = digits.slice(7).map((d) => EAN_R[d]!).join('');
  return `101${left}01010${right}101`;
}

/**
 * A PNG photo of the EAN-13 barcode `code`, black bars on white with quiet zones
 * (as printed on a package): read by the page in the barcode E2E test (T32).
 */
export function ean13Png(code: string, moduleWidth = 3, height = 120): Buffer {
  const quiet = 12;
  const modules = '0'.repeat(quiet) + ean13Modules(code) + '0'.repeat(quiet);
  const width = modules.length * moduleWidth;
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8; // bit depth
  header[9] = 0; // colour type: greyscale
  const margin = Math.round(height * 0.15);
  const rows: Buffer[] = [];
  for (let y = 0; y < height; y += 1) {
    const row = Buffer.alloc(1 + width, 255); // filter byte + white pixels
    row[0] = 0;
    if (y >= margin && y < height - margin) {
      for (let x = 0; x < width; x += 1) {
        if (modules[Math.floor(x / moduleWidth)] === '1') row[1 + x] = 0;
      }
    }
    rows.push(row);
  }
  const signature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  return Buffer.concat([
    signature,
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}
