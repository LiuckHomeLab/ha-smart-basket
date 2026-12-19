// Smart Basket — generazione locale barcode/QR e decodifica da immagine.
// Nessun servizio esterno: Code 128 (set B, set C per numeri pari),
// EAN-13/EAN-8/UPC-A quando il codice è numerico della lunghezza giusta,
// QR byte-mode ECC M versioni 1-10. La decodifica usa BarcodeDetector
// dove il browser/WebView lo espone (camera o immagine); altrove la card
// dichiara il limite e resta l'inserimento manuale con anteprima.
(function () {
  "use strict";

  // --- Code 128 ---------------------------------------------------------
  // Larghezze elementi (barra,spazio,...) per valore 0..106, somma 11
  // (stop fisico 2331112, 13 moduli). Tabella standard Code 128.
  const C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 " +
    "132212 221213 221312 231212 112232 122132 122231 113222 123122 123221 " +
    "223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 " +
    "322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 " +
    "132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 " +
    "313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 " +
    "312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 " +
    "141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 " +
    "241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 " +
    "421211 212141 214121 412121 111143 111341 131141 114113 114311 411113 " +
    "411311 113141 114131 311141 411131 211412 211214 211232 233111").split(" ");

  function code128Values(text) {
    const clean = String(text || "");
    if (!clean || /[^\x20-\x7e]/.test(clean)) return null;
    let values;
    if (/^\d+$/.test(clean) && clean.length >= 4 && clean.length % 2 === 0) {
      values = [105];
      for (let i = 0; i < clean.length; i += 2)
        values.push(Number(clean.slice(i, i + 2)));
    } else {
      values = [104, ...[...clean].map(ch => ch.charCodeAt(0) - 32)];
    }
    const check = values.reduce(
      (sum, v, i) => (sum + (i === 0 ? v : v * i)) % 103, 0);
    return [...values, check, 106];
  }

  function modulesFromWidths(widthsList) {
    const modules = [];
    for (const widths of widthsList) {
      let bar = true;
      for (const digit of widths) {
        for (let i = 0; i < Number(digit); i++) modules.push(bar ? 1 : 0);
        bar = !bar;
      }
    }
    return modules;
  }

  function code128Modules(text) {
    const values = code128Values(text);
    if (!values) return null;
    return modulesFromWidths(values.map(
      v => v === 106 ? "2331112" : C128[v]));
  }

  // --- EAN / UPC --------------------------------------------------------
  const EAN_L = ["0001101", "0011001", "0010011", "0111101", "0100011",
    "0110001", "0101111", "0111011", "0110111", "0001011"];
  const EAN_G = ["0100111", "0110011", "0011011", "0100001", "0011101",
    "0111001", "0000101", "0010001", "0001001", "0010111"];
  const EAN_R = EAN_L.map(p => p.split("").map(b => b === "1" ? "0" : "1").join(""));
  const EAN13_PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
    "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"];

  function eanChecksum(digits) {
    // digits senza cifra di controllo; pesi alternati 3/1 da destra.
    let sum = 0;
    for (let i = digits.length - 1, w = 3; i >= 0; i--, w = w === 3 ? 1 : 3)
      sum += Number(digits[i]) * w;
    return (10 - (sum % 10)) % 10;
  }

  function ean13Modules(code) {
    if (!/^\d{13}$/.test(code)) return null;
    if (eanChecksum(code.slice(0, 12)) !== Number(code[12])) return null;
    const parity = EAN13_PARITY[Number(code[0])];
    let bits = "101";
    for (let i = 1; i <= 6; i++)
      bits += (parity[i - 1] === "L" ? EAN_L : EAN_G)[Number(code[i])];
    bits += "01010";
    for (let i = 7; i <= 12; i++) bits += EAN_R[Number(code[i])];
    return (bits + "101").split("").map(Number);
  }

  function ean8Modules(code) {
    if (!/^\d{8}$/.test(code)) return null;
    if (eanChecksum(code.slice(0, 7)) !== Number(code[7])) return null;
    let bits = "101";
    for (let i = 0; i < 4; i++) bits += EAN_L[Number(code[i])];
    bits += "01010";
    for (let i = 4; i < 8; i++) bits += EAN_R[Number(code[i])];
    return (bits + "101").split("").map(Number);
  }

  function upcAModules(code) {
    if (!/^\d{12}$/.test(code)) return null;
    // UPC-A = EAN-13 con zero iniziale (controllo coerente).
    return ean13Modules("0" + code);
  }

  function detectFormat(code) {
    const clean = String(code || "").replace(/[\s-]+/g, "");
    if (/^\d{13}$/.test(clean) && ean13Modules(clean)) return "ean_13";
    if (/^\d{8}$/.test(clean) && ean8Modules(clean)) return "ean_8";
    if (/^\d{12}$/.test(clean) && upcAModules(clean)) return "upc_a";
    return "code_128";
  }

  // Moduli barcode per il formato richiesto. Formati non generabili
  // localmente (code_39/upc_e) ricadono su Code 128 con lo stesso
  // contenuto: la cassa legge il codice, cambia solo la simbologia.
  function barcodeModules(code, format) {
    const raw = String(code || "").trim();
    const compact = raw.replace(/[\s-]+/g, "");
    const fmt = !format || format === "auto" ? detectFormat(raw) : format;
    let modules = null, used = fmt;
    if (fmt === "ean_13") modules = ean13Modules(compact);
    else if (fmt === "ean_8") modules = ean8Modules(compact);
    else if (fmt === "upc_a") modules = upcAModules(compact);
    if (!modules) {
      modules = code128Modules(compact || raw);
      used = "code_128";
    }
    return modules ? { modules, format: used } : null;
  }

  function barcodeSvg(code, format, height) {
    const result = barcodeModules(code, format);
    if (!result) return null;
    const quiet = 10;
    const width = result.modules.length + quiet * 2;
    const h = height || 112;
    let rects = "", x = quiet;
    for (const bit of result.modules) {
      if (bit) rects += `<rect x="${x}" y="0" width="1" height="${h}"/>`;
      x++;
    }
    return {
      format: result.format,
      svg: `<svg viewBox="0 0 ${width} ${h}" preserveAspectRatio="none" ` +
        `role="img" aria-label="Codice a barre" ` +
        `style="width:100%;height:${h}px;display:block;background:#fff">` +
        `<g fill="#111">${rects}</g></svg>`,
    };
  }

  // --- QR byte mode, ECC M, versioni 1-10 ------------------------------
  const QR_TABLE = [
    // [totale codeword, ec per blocco, [[blocchi, data/blocco], ...], resto bit]
    [26, 10, [[1, 16]], 0],
    [44, 16, [[1, 28]], 7],
    [70, 26, [[1, 44]], 7],
    [100, 18, [[2, 32]], 7],
    [134, 24, [[2, 43]], 7],
    [172, 16, [[4, 27]], 7],
    [196, 18, [[4, 31]], 0],
    [242, 22, [[2, 38], [2, 39]], 0],
    [292, 22, [[3, 36], [2, 37]], 0],
    [346, 26, [[4, 43], [1, 44]], 0],
  ];
  const QR_ALIGN = [[], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34],
    [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];

  const GF_EXP = new Array(512), GF_LOG = new Array(256);
  (() => {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      GF_EXP[i] = x; GF_LOG[x] = i;
      x <<= 1; if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
  })();
  const gfMul = (a, b) => a && b ? GF_EXP[GF_LOG[a] + GF_LOG[b]] : 0;

  function rsGenerator(degree) {
    let poly = [1];
    for (let i = 0; i < degree; i++) {
      const next = new Array(poly.length + 1).fill(0);
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= gfMul(poly[j], GF_EXP[i]);
        next[j + 1] ^= poly[j];
      }
      poly = next;
    }
    return poly;
  }

  function rsEc(data, degree) {
    const gen = rsGenerator(degree);
    const res = new Array(degree).fill(0);
    for (const byte of data) {
      const factor = byte ^ res.shift();
      res.push(0);
      for (let i = 0; i < degree; i++)
        res[i] ^= gfMul(gen[degree - 1 - i] ?? gen[i], factor);
    }
    return res;
  }

  function qrDataCodewords(bytes, version) {
    const [, , groups] = QR_TABLE[version - 1];
    const capacity = groups.reduce((s, [n, d]) => s + n * d, 0);
    const bits = [];
    const push = (value, length) => {
      for (let i = length - 1; i >= 0; i--) bits.push((value >> i) & 1);
    };
    push(0b0100, 4); // byte mode
    push(bytes.length, version >= 10 ? 16 : 8);
    bytes.forEach(b => push(b, 8));
    if (bits.length > capacity * 8) return null;
    push(0, Math.min(4, capacity * 8 - bits.length));
    while (bits.length % 8) bits.push(0);
    const out = [];
    for (let i = 0; i < bits.length; i += 8)
      out.push(bits.slice(i, i + 8).reduce((v, b) => (v << 1) | b, 0));
    for (let pad = 0xec; out.length < capacity; pad ^= 0xec ^ 0x11)
      out.push(pad);
    return out;
  }

  function qrFinalBits(bytes, version) {
    const [, ecLen, groups, remainder] = QR_TABLE[version - 1];
    const data = qrDataCodewords(bytes, version);
    if (!data) return null;
    const blocks = [];
    let offset = 0;
    for (const [count, size] of groups)
      for (let i = 0; i < count; i++) {
        const block = data.slice(offset, offset + size);
        offset += size;
        blocks.push({ data: block, ec: rsEc(block, ecLen) });
      }
    const out = [];
    const maxData = Math.max(...blocks.map(b => b.data.length));
    for (let i = 0; i < maxData; i++)
      for (const b of blocks) if (i < b.data.length) out.push(b.data[i]);
    for (let i = 0; i < ecLen; i++)
      for (const b of blocks) out.push(b.ec[i]);
    const bits = [];
    out.forEach(byte => {
      for (let i = 7; i >= 0; i--) bits.push((byte >> i) & 1);
    });
    for (let i = 0; i < remainder; i++) bits.push(0);
    return bits;
  }

  function qrMatrix(text) {
    const bytes = [...new TextEncoder().encode(String(text || ""))];
    if (!bytes.length) return null;
    let version = 0;
    for (let v = 1; v <= 10; v++) {
      const capacity = QR_TABLE[v - 1][2].reduce((s, [n, d]) => s + n * d, 0);
      const needed = 4 + (v >= 10 ? 16 : 8) + bytes.length * 8;
      if (needed <= capacity * 8) { version = v; break; }
    }
    if (!version) return null;
    const size = version * 4 + 17;
    const matrix = Array.from({ length: size }, () => new Array(size).fill(null));
    const set = (x, y, value) => {
      if (x >= 0 && x < size && y >= 0 && y < size) matrix[y][x] = value;
    };
    const finder = (x0, y0) => {
      for (let dy = -1; dy <= 7; dy++)
        for (let dx = -1; dx <= 7; dx++) {
          const ring = dx === -1 || dx === 7 || dy === -1 || dy === 7;
          const border = dx === 0 || dx === 6 || dy === 0 || dy === 6;
          const core = dx >= 2 && dx <= 4 && dy >= 2 && dy <= 4;
          set(x0 + dx, y0 + dy, ring ? 0 : border || core ? 1 : 0);
        }
    };
    finder(0, 0); finder(size - 7, 0); finder(0, size - 7);
    for (let i = 8; i < size - 8; i++) {
      set(i, 6, i % 2 === 0 ? 1 : 0);
      set(6, i, i % 2 === 0 ? 1 : 0);
    }
    for (const cy of QR_ALIGN[version - 1])
      for (const cx of QR_ALIGN[version - 1]) {
        if (matrix[cy][cx] !== null) continue;
        for (let dy = -2; dy <= 2; dy++)
          for (let dx = -2; dx <= 2; dx++)
            set(cx + dx, cy + dy,
              Math.max(Math.abs(dx), Math.abs(dy)) === 1 ? 0 : 1);
      }
    set(8, size - 8, 1); // modulo scuro
    // Riserva aree formato/versione.
    for (let i = 0; i < 9; i++) {
      if (matrix[8][i] === null) matrix[8][i] = 0;
      if (matrix[i][8] === null) matrix[i][8] = 0;
    }
    for (let i = 0; i < 8; i++) {
      if (matrix[8][size - 1 - i] === null) matrix[8][size - 1 - i] = 0;
      if (matrix[size - 1 - i][8] === null) matrix[size - 1 - i][8] = 0;
    }
    if (version >= 7)
      for (let i = 0; i < 6; i++)
        for (let j = 0; j < 3; j++) {
          matrix[i][size - 11 + j] = 0;
          matrix[size - 11 + j][i] = 0;
        }
    // Dati a zigzag dal basso a destra, maschera 0: (riga+colonna) pari.
    const bits = qrFinalBits(bytes, version);
    let bitIndex = 0, upward = true;
    for (let x = size - 1; x > 0; x -= 2) {
      if (x === 6) x = 5;
      for (let n = 0; n < size; n++) {
        const y = upward ? size - 1 - n : n;
        for (const xx of [x, x - 1]) {
          if (matrix[y][xx] !== null) continue;
          let bit = bitIndex < bits.length ? bits[bitIndex++] : 0;
          if ((xx + y) % 2 === 0) bit ^= 1;
          matrix[y][xx] = bit;
        }
      }
      upward = !upward;
    }
    // Informazioni formato: ECC M = 00, maschera 0, BCH + maschera nota.
    const formatData = 0b00000;
    let rem = formatData;
    for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
    const formatBits = ((formatData << 10) | rem) ^ 0x5412;
    const formatBit = i => (formatBits >> i) & 1;
    for (let i = 0; i <= 5; i++) matrix[8][i] = formatBit(i);
    matrix[8][7] = formatBit(6);
    matrix[8][8] = formatBit(7);
    matrix[7][8] = formatBit(8);
    for (let i = 9; i < 15; i++) matrix[14 - i][8] = formatBit(i);
    for (let i = 0; i < 8; i++) matrix[8][size - 1 - i] = formatBit(i);
    for (let i = 8; i < 15; i++) matrix[size - 15 + i][8] = formatBit(i);
    matrix[size - 8][8] = 1;
    if (version >= 7) {
      let vRem = version;
      for (let i = 0; i < 12; i++)
        vRem = (vRem << 1) ^ ((vRem >> 11) * 0x1f25);
      const versionBits = (version << 12) | vRem;
      for (let i = 0; i < 18; i++) {
        const bit = (versionBits >> i) & 1;
        matrix[Math.floor(i / 3)][size - 11 + (i % 3)] = bit;
        matrix[size - 11 + (i % 3)][Math.floor(i / 3)] = bit;
      }
    }
    return { version, size, matrix };
  }

  function qrSvg(text, px) {
    const qr = qrMatrix(text);
    if (!qr) return null;
    const quiet = 4, total = qr.size + quiet * 2;
    let rects = "";
    qr.matrix.forEach((row, y) => row.forEach((bit, x) => {
      if (bit) rects += `<rect x="${x + quiet}" y="${y + quiet}" width="1" height="1"/>`;
    }));
    const size = px || 220;
    return {
      version: qr.version,
      svg: `<svg viewBox="0 0 ${total} ${total}" role="img" aria-label="QR" ` +
        `style="width:${size}px;height:${size}px;max-width:100%;display:block;` +
        `margin:0 auto;background:#fff"><g fill="#111">${rects}</g></svg>`,
    };
  }

  // --- Decodifica da immagine ------------------------------------------
  const DECODE_FORMATS = ["qr_code", "code_128", "ean_13", "ean_8",
    "upc_a", "upc_e", "code_39", "itf", "data_matrix", "aztec", "pdf417"];

  function imageDecodeCapability(env) {
    const e = env || (typeof window !== "undefined" ? window : {});
    const detector = typeof e.BarcodeDetector === "function";
    const bitmap = typeof e.createImageBitmap === "function";
    const reasons = [];
    if (!detector)
      reasons.push("BarcodeDetector non disponibile in questo browser/WebView (tipico di Safari e app iOS)");
    return { decode: detector, detector, bitmap, reasons };
  }

  async function _detector(env) {
    let formats = DECODE_FORMATS;
    if (typeof env.BarcodeDetector.getSupportedFormats === "function") {
      const supported = await env.BarcodeDetector.getSupportedFormats();
      formats = formats.filter(f => supported.includes(f));
    }
    if (!formats.length) throw new Error("nessun formato supportato");
    return new env.BarcodeDetector({ formats });
  }

  async function _imageSource(file, env) {
    if (typeof env.createImageBitmap === "function") {
      try { return await env.createImageBitmap(file); } catch (e) { /* fallback */ }
    }
    if (typeof env.Image === "function" && env.URL?.createObjectURL) {
      const url = env.URL.createObjectURL(file);
      try {
        return await new Promise((resolve, reject) => {
          const img = new env.Image();
          img.onload = () => resolve(img);
          img.onerror = reject;
          img.src = url;
        });
      } finally {
        // L'URL si revoca dopo il decode: lo gestisce il chiamante via
        // proprietà temporanea; qui resta valido finché serve.
        setTimeout(() => env.URL.revokeObjectURL(url), 30000);
      }
    }
    throw new Error("immagine non caricabile in questo browser");
  }

  function _rotated(source, angle, env) {
    if (!angle || typeof env.document?.createElement !== "function")
      return null;
    const w = source.width || source.naturalWidth;
    const h = source.height || source.naturalHeight;
    if (!w || !h) return null;
    const canvas = env.document.createElement("canvas");
    canvas.width = angle % 180 ? h : w;
    canvas.height = angle % 180 ? w : h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate(angle * Math.PI / 180);
    ctx.drawImage(source, -w / 2, -h / 2);
    return canvas;
  }

  // Decodifica tutti i codici in una foto/screenshot. Ritorna
  // [{rawValue, format}] (vuoto se nessuno). Prova anche rotazioni,
  // perché screenshot e foto possono essere girati.
  async function decodeImageFile(file, env) {
    const e = env || (typeof window !== "undefined" ? window : {});
    const cap = imageDecodeCapability(e);
    if (!cap.decode)
      throw new Error(cap.reasons.join("; ") || "decodifica non disponibile");
    const detector = await _detector(e);
    const source = await _imageSource(file, e);
    try {
      for (const angle of [0, 90, 270, 180]) {
        const target = angle ? _rotated(source, angle, e) : source;
        if (!target) continue;
        const found = await detector.detect(target);
        const codes = (found || [])
          .filter(c => c && c.rawValue)
          .map(c => ({ rawValue: String(c.rawValue),
                       format: c.format || "auto" }));
        if (codes.length) return codes;
      }
      return [];
    } finally {
      if (source && typeof source.close === "function") source.close();
    }
  }

  const api = { code128Values, code128Modules, ean13Modules, ean8Modules,
    upcAModules, detectFormat, barcodeModules, barcodeSvg, qrMatrix,
    qrSvg, imageDecodeCapability, decodeImageFile, DECODE_FORMATS };
  if (typeof globalThis !== "undefined") globalThis.SmartBasketLoyaltyCodes = api;
  globalThis.JarvisLoyaltyCodes = api; // alias legacy
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
