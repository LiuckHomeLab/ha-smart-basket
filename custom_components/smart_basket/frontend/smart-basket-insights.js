// Smart Basket — logica pura lista spesa: ricorrenti, previsione
// esaurimento, codici a barre. Nessun accesso a DOM/HA qui: testabile
// fuori da Home Assistant (tests/js/shopping-insights.test.mjs).
//
// Onestà della previsione: si basa SOLO sugli acquisti osservati dalla
// card (tocco "comprato", registrati lato HA con timestamp del server).
// Gli "Ultimi acquisti" già nella lista todo non hanno data e non vengono
// retrodatati. Con meno di 3 acquisti osservati non si prevede nulla:
// si dichiara "storico insufficiente". La confidenza è sempre esplicita.
(function () {
  "use strict";
  const DAY = 86400000;

  const norm = s => String(s || "").toLowerCase().normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "").replace(/['’]/g, " ")
    .replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();

  const median = values => {
    if (!values.length) return null;
    const sorted = [...values].sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid]
      : (sorted[mid - 1] + sorted[mid]) / 2;
  };

  // Previsione esaurimento da date di acquisto osservate (ISO o ms).
  // Ritorna sempre {purchases, confidence, ...}: con <3 acquisti
  // confidence "insufficiente" e nessuna data prevista inventata.
  function forecast(purchaseDates, now) {
    const times = (purchaseDates || [])
      .map(d => (typeof d === "number" ? d : Date.parse(d)))
      .filter(t => Number.isFinite(t)).sort((a, b) => a - b);
    const purchases = times.length;
    const base = { purchases, lastPurchase: purchases ? times[purchases - 1] : null };
    if (purchases < 3)
      return { ...base, confidence: "insufficiente", intervalDays: null,
        predictedAt: null, daysUntil: null,
        reason: purchases === 0 ? "nessun acquisto osservato dalla card"
          : `solo ${purchases} acquist${purchases === 1 ? "o" : "i"} osservat${purchases === 1 ? "o" : "i"}: servono almeno 3` };
    const intervals = [];
    for (let i = 1; i < times.length; i++)
      intervals.push((times[i] - times[i - 1]) / DAY);
    const intervalDays = median(intervals);
    if (!intervalDays || intervalDays <= 0)
      return { ...base, confidence: "insufficiente", intervalDays: null,
        predictedAt: null, daysUntil: null,
        reason: "acquisti troppo ravvicinati per stimare un ritmo" };
    // Regolarità: scarto medio relativo degli intervalli (la mediana
    // dello scarto nasconderebbe un lungo buco tra acquisti ravvicinati).
    const spread = intervals.reduce(
      (sum, v) => sum + Math.abs(v - intervalDays), 0)
      / intervals.length / intervalDays;
    let confidence = "bassa";
    if (purchases >= 5 && spread <= 0.35) confidence = "alta";
    else if (purchases >= 4 && spread <= 0.6) confidence = "media";
    const predictedAt = base.lastPurchase + intervalDays * DAY;
    const at = typeof now === "number" ? now : Date.now();
    return { ...base, confidence, intervalDays,
      predictedAt, daysUntil: Math.round((predictedAt - at) / DAY),
      spread,
      reason: `${purchases} acquisti osservati, ritmo mediano ${Math.round(intervalDays)} gg` };
  }

  // Suggerimenti ricorrenti: prodotti NON già da comprare, ordinati per
  // urgenza (previsione scaduta/in arrivo) poi frequenza. Include gli
  // "Ultimi acquisti" senza storico (frequenza ignota, dichiarata) così
  // la sezione è utile da subito senza inventare date.
  // history: {chiave: {name, purchases:[iso], added:[iso]}}
  // doneNames: nomi in "Ultimi acquisti"; activeNames: già in lista.
  function recurring(history, doneNames, activeNames, now, limit) {
    const active = new Set((activeNames || []).map(norm));
    const seen = new Map();
    for (const [key, rec] of Object.entries(history || {})) {
      if (!rec || active.has(key)) continue;
      const f = forecast(rec.purchases, now);
      seen.set(key, { key, name: rec.name || key,
        purchases: f.purchases, added: (rec.added || []).length,
        forecast: f, fromDone: false });
    }
    for (const name of doneNames || []) {
      const key = norm(name);
      if (!key || active.has(key)) continue;
      if (seen.has(key)) { seen.get(key).fromDone = true; continue; }
      seen.set(key, { key, name, purchases: 0, added: 0,
        forecast: forecast([], now), fromDone: true });
    }
    const rank = item => {
      const f = item.forecast;
      if (f.daysUntil !== null && f.daysUntil <= 0) return 0; // in ritardo
      if (f.daysUntil !== null && f.daysUntil <= 3) return 1; // in arrivo
      if (item.purchases >= 2) return 2;                       // frequente
      return 3;                                                // ultimi acquisti
    };
    return [...seen.values()]
      .filter(item => item.purchases >= 2 || item.fromDone)
      .sort((a, b) => rank(a) - rank(b)
        || (a.forecast.daysUntil ?? 9999) - (b.forecast.daysUntil ?? 9999)
        || b.purchases - a.purchases
        || String(a.name).localeCompare(String(b.name), "it"))
      .slice(0, Math.max(1, Math.min(24, limit || 8)));
  }

  // Codice a barre: EAN-8/13, UPC, GTIN-14 numerici; Code 128 breve.
  function normalizeBarcode(code) {
    const text = String(code || "").replace(/\s+/g, "").toUpperCase();
    if (!/^[0-9A-Z][0-9A-Z-]{5,31}$/.test(text)) return "";
    if (/^[0-9]+$/.test(text) && ![8, 12, 13, 14].includes(text.length))
      return "";
    return text;
  }

  // Capacità scansione reale in questo browser/WebView. Niente funzione
  // finta: se manca BarcodeDetector (Safari/iOS WKWebView) o la camera
  // (contesto non sicuro, permesso negato) la card lo dichiara e offre
  // inserimento manuale del codice. Android WebView/Chrome: in genere
  // BarcodeDetector c'è, ma dipende da versione e permessi dell'app.
  function barcodeCapability(env) {
    const e = env || (typeof window !== "undefined" ? window : {});
    const secure = e.isSecureContext !== false;
    const detector = typeof e.BarcodeDetector === "function";
    const camera = !!(e.navigator && e.navigator.mediaDevices
      && typeof e.navigator.mediaDevices.getUserMedia === "function");
    const reasons = [];
    if (!secure) reasons.push("contesto non sicuro: la camera richiede HTTPS");
    if (!detector) reasons.push("BarcodeDetector non disponibile in questo browser/WebView (tipico di Safari e app iOS)");
    if (!camera) reasons.push("camera non accessibile da questa pagina (getUserMedia assente)");
    return { scan: secure && detector && camera, secure, detector, camera,
      reasons };
  }

  const api = { norm, median, forecast, recurring, normalizeBarcode,
    barcodeCapability };
  if (typeof globalThis !== "undefined") globalThis.SmartBasketInsights = api;
  globalThis.JarvisShoppingInsights = api; // alias legacy
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
