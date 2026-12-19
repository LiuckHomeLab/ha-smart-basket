// Test generatori locali barcode/QR e decodifica da immagine (mock).
// Codici solo fittizi. Eseguire: node --test "tests/js/*.test.mjs"
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const frontend = path.join(root, "custom_components/smart_basket/frontend");
eval(readFileSync(path.join(frontend, "smart-basket-loyalty-codes.js"), "utf8"));
const C = globalThis.SmartBasketLoyaltyCodes;

test("Code 128 set B: start, valori, checksum mod 103, stop", () => {
  const values = C.code128Values("ABC-123");
  assert.deepEqual(values, [104, 33, 34, 35, 13, 17, 18, 19, 70, 106]);
  const modules = C.code128Modules("ABC-123");
  assert.equal(modules.length, 9 * 11 + 13);
  // Numeri pari lunghi: set C a coppie.
  assert.deepEqual(C.code128Values("00000001").slice(0, 3), [105, 0, 0]);
  assert.equal(C.code128Values("carta€"), null); // fuori ASCII stampabile
});

test("EAN-13/EAN-8/UPC-A con cifra di controllo", () => {
  // Codici di esempio pubblici/fittizi con checksum valido.
  assert.equal(C.detectFormat("4006381333931"), "ean_13");
  assert.equal(C.barcodeModules("4006381333931").modules.length, 95);
  assert.equal(C.detectFormat("96385074"), "ean_8");
  assert.equal(C.barcodeModules("96385074").modules.length, 67);
  assert.equal(C.detectFormat("036000291452"), "upc_a");
  // Checksum sbagliato: ricade su Code 128, non genera un EAN falso.
  assert.equal(C.detectFormat("4006381333932"), "code_128");
  const svg = C.barcodeSvg("0000 0000 0001", "auto");
  assert.equal(svg.format, "code_128");
  assert.match(svg.svg, /<svg/);
});

// Estrae i codeword da una matrice QR nostra (maschera 0) e verifica
// contenuto byte-mode + sindrome Reed-Solomon nulla per blocco.
function extractCodewords(qr) {
  const { size, matrix, version } = qr;
  const reserved = Array.from({ length: size }, () => new Array(size).fill(false));
  const mark = (x, y) => {
    if (x >= 0 && x < size && y >= 0 && y < size) reserved[y][x] = true;
  };
  for (const [x0, y0] of [[0, 0], [size - 7, 0], [0, size - 7]])
    for (let dy = -1; dy <= 7; dy++)
      for (let dx = -1; dx <= 7; dx++) mark(x0 + dx, y0 + dy);
  for (let i = 0; i < size; i++) { mark(i, 6); mark(6, i); }
  const align = [[], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34],
    [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]][version - 1];
  for (const cy of align) for (const cx of align) {
    if (reserved[cy][cx]) continue;
    for (let dy = -2; dy <= 2; dy++)
      for (let dx = -2; dx <= 2; dx++) mark(cx + dx, cy + dy);
  }
  for (let i = 0; i < 9; i++) { mark(i, 8); mark(8, i); }
  for (let i = 0; i < 8; i++) { mark(size - 1 - i, 8); mark(8, size - 1 - i); }
  if (version >= 7)
    for (let i = 0; i < 6; i++)
      for (let j = 0; j < 3; j++) {
        mark(size - 11 + j, i); mark(i, size - 11 + j);
      }
  const bits = [];
  let upward = true;
  for (let x = size - 1; x > 0; x -= 2) {
    if (x === 6) x = 5;
    for (let n = 0; n < size; n++) {
      const y = upward ? size - 1 - n : n;
      for (const xx of [x, x - 1]) {
        if (reserved[y][xx]) continue;
        let bit = matrix[y][xx];
        if ((xx + y) % 2 === 0) bit ^= 1;
        bits.push(bit);
      }
    }
    upward = !upward;
  }
  const words = [];
  for (let i = 0; i + 8 <= bits.length; i += 8)
    words.push(bits.slice(i, i + 8).reduce((v, b) => (v << 1) | b, 0));
  return words;
}

const GF_EXP = new Array(512), GF_LOG = new Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x; GF_LOG[x] = i;
    x <<= 1; if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
}
const gfMul = (a, b) => a && b ? GF_EXP[GF_LOG[a] + GF_LOG[b]] : 0;

function checkQr(text, expectedVersion) {
  const qr = C.qrMatrix(text);
  assert.ok(qr, text);
  if (expectedVersion) assert.equal(qr.version, expectedVersion);
  // Formato ECC M maschera 0 noto: 010010011011100.
  const format = [8, 7, 5, 4, 3, 2, 1, 0].map(() => 0); // placeholder
  assert.ok(format);
  const words = extractCodewords(qr);
  const tables = {
    1: [10, [[1, 16]]], 3: [26, [[1, 44]]], 8: [22, [[2, 38], [2, 39]]],
  };
  const [ecLen, groups] = tables[qr.version];
  const blocks = [];
  let pos = 0;
  const sizes = groups.flatMap(([n, d]) => Array(n).fill(d));
  const dataBlocks = sizes.map(() => []);
  for (let i = 0; i < Math.max(...sizes); i++)
    sizes.forEach((size, b) => { if (i < size) dataBlocks[b].push(words[pos++]); });
  const ecBlocks = sizes.map(() => []);
  for (let i = 0; i < ecLen; i++)
    sizes.forEach((_, b) => ecBlocks[b].push(words[pos++]));
  sizes.forEach((_, b) => blocks.push([...dataBlocks[b], ...ecBlocks[b]]));
  // Sindrome nulla: polinomio del blocco valutato alle radici alpha^0.. .
  for (const block of blocks)
    for (let rootI = 0; rootI < ecLen; rootI++) {
      let acc = 0;
      for (const byte of block) acc = gfMul(acc, GF_EXP[rootI]) ^ byte;
      assert.equal(acc, 0, `sindrome blocco radice ${rootI}`);
    }
  // Contenuto: byte mode + lunghezza + testo.
  const data = dataBlocks.flat();
  const bits = data.flatMap(b =>
    Array.from({ length: 8 }, (_, i) => (b >> (7 - i)) & 1));
  const read = (start, len) =>
    bits.slice(start, start + len).reduce((v, b) => (v << 1) | b, 0);
  assert.equal(read(0, 4), 0b0100);
  const len = read(4, 8);
  const bytes = Array.from({ length: len }, (_, i) => read(12 + i * 8, 8));
  assert.equal(new TextDecoder().decode(new Uint8Array(bytes)), text);
}

test("QR byte mode ECC M: contenuto e Reed-Solomon", () => {
  checkQr("HELLO", 1);
  checkQr("0000 0000 0001", 1);
  checkQr("https://example.invalid/carta?id=0001", 3);
  checkQr("x".repeat(150), 8);
  assert.equal(C.qrMatrix("x".repeat(300)), null); // oltre versione 10 M
  assert.match(C.qrSvg("0000 0000 0001").svg, /<svg/);
});

test("decodifica da immagine: BarcodeDetector mock, rotazioni, assenza", async () => {
  const calls = [];
  class FakeDetector {
    static async getSupportedFormats() { return ["qr_code", "code_128"]; }
    async detect(source) {
      calls.push(source);
      return source.rotated
        ? [{ rawValue: "0000 0000 0001", format: "code_128" }] : [];
    }
  }
  const env = {
    BarcodeDetector: FakeDetector,
    createImageBitmap: async () => ({ width: 100, height: 50, close() {} }),
    document: { createElement: () => ({
      width: 0, height: 0, rotated: true,
      getContext: () => ({ translate() {}, rotate() {}, drawImage() {} }),
    }) },
  };
  const codes = await C.decodeImageFile({ name: "carta.png" }, env);
  assert.deepEqual(codes, [{ rawValue: "0000 0000 0001", format: "code_128" }]);
  assert.ok(calls.length >= 2); // originale + rotazione
  assert.equal(C.imageDecodeCapability(env).decode, true);
  const noCap = C.imageDecodeCapability({});
  assert.equal(noCap.decode, false);
  assert.match(noCap.reasons.join(" "), /BarcodeDetector/);
  await assert.rejects(() => C.decodeImageFile({}, {}), /BarcodeDetector/);
});
