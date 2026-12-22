// Smart Basket — editor visivo della card (getConfigElement).
// Campi gestiti da form; chiavi complesse (notify_services) preservate.
// Copia/incolla JSON completo e annulla/ripeti inclusi. Accetta in
// incolla sia custom:smart-basket-card sia il legacy
// custom:jarvis-shopping-card, preservando il type della dashboard.
const SBBase = typeof HTMLElement !== "undefined" ? HTMLElement : class {};
const sbEsc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const SB_CARD_TYPES = ["custom:smart-basket-card", "custom:jarvis-shopping-card"];

const SB_SCHEMAS = {
  shopping: {
    cardType: "custom:smart-basket-card",
    note: "La notifica «Inizia spesa» resta senza destinatari di default: " +
      "imposta qui il servizio (es. notify.mobile_app_telefono) oppure lascialo vuoto. " +
      "notify_services (più servizi) si imposta solo da YAML ed è preservato. " +
      "Ricorrenti e previsione usano solo gli acquisti osservati dalla card " +
      "(storico lato HA): all'inizio la confidenza è dichiarata insufficiente. " +
      "La scansione barcode usa la camera solo dove il browser la espone " +
      "davvero; foto/screenshot si decodificano dove BarcodeDetector " +
      "supporta le immagini, altrove resta l'inserimento manuale. " +
      "Le carte fedeltà stanno lato HA: personali visibili solo al " +
      "proprietario (controllo lato server), famiglia condivise.",
    fields: [
      { name: "entity", label: "Lista (entità todo)", required: true,
        selector: { entity: { domain: "todo" } } },
      { name: "title", label: "Titolo (vuoto = nome della lista)",
        selector: { text: {} } },
      { name: "show_completed", label: "Mostra «Ultimi acquisti»", default: true,
        selector: { boolean: {} } },
      { name: "notify_service", label: "Servizio notifica «Inizia spesa» (vuoto = nessuno)",
        selector: { text: {} } },
      { name: "notify_url", label: "URL apertura al tocco della notifica",
        selector: { text: {} } },
      { name: "show_recurring", label: "Mostra suggerimenti ricorrenti",
        default: true, selector: { boolean: {} } },
      { name: "recurring_limit", label: "Quanti suggerimenti ricorrenti",
        default: 8, selector: { number: { min: 1, max: 24, step: 1, mode: "box" } } },
      { name: "show_forecast",
        label: "Previsione esaurimento (da acquisti osservati, con confidenza)",
        default: true, selector: { boolean: {} } },
      { name: "show_barcode", label: "Pulsante codice a barre",
        default: true, selector: { boolean: {} } },
      { name: "show_loyalty", label: "Sezione carte fedeltà",
        default: true, selector: { boolean: {} } },
      { name: "barcode_lookup",
        label: "Ricerca prodotto online da codice (Open Food Facts, invia solo il codice)",
        default: false, selector: { boolean: {} } },
    ],
  },
};

// Pulizia config in uscita: preserva le chiavi non gestite, rimuove vuoti e
// valori uguali al default (il false esplicito resta se il default è true).
function sbCleanConfig(schemaKey, config) {
  const schema = SB_SCHEMAS[schemaKey];
  const out = { ...(config || {}) };
  for (const field of schema.fields) {
    let value = out[field.name];
    if (value === "" || value === null || value === undefined ||
        (Array.isArray(value) && !value.length)) {
      delete out[field.name];
      continue;
    }
    if (field.selector?.number && value !== undefined) value = Number(value);
    if (field.selector?.entity?.multiple && typeof value === "string")
      value = value.split(",").map(v => v.trim()).filter(Boolean);
    if (field.default !== undefined && value === field.default) {
      delete out[field.name];
      continue;
    }
    out[field.name] = value;
  }
  return out;
}

function sbEditorData(schemaKey, config) {
  const data = { ...(config || {}) };
  for (const field of SB_SCHEMAS[schemaKey].fields)
    if (data[field.name] === undefined && field.default !== undefined)
      data[field.name] = field.default;
  return data;
}

// --- Copia/incolla + annulla modifica: logica pura, testabile ----------
// Copia: JSON completo della configurazione (type incluso se presente).
// Incolla: accetta solo un oggetto JSON; se dichiara un type diverso da
// quello della card in modifica viene rifiutato senza toccare nulla.
function sbSerializeConfig(config) {
  return JSON.stringify(config || {}, null, 2);
}
function sbParsePastedConfig(text, expectedType) {
  let parsed;
  try { parsed = JSON.parse(String(text || "").trim()); }
  catch (e) { return { ok: false, error: "Testo incollato non è JSON valido." }; }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
    return { ok: false, error: "La configurazione deve essere un oggetto JSON." };
  const expected = Array.isArray(expectedType) ? expectedType
    : expectedType ? [expectedType] : [];
  if (parsed.type && expected.length && !expected.includes(parsed.type))
    return { ok: false,
      error: `Configurazione di un'altra card (${parsed.type}): non applicata.` };
  return { ok: true, config: parsed };
}
const sbSameConfig = (a, b) =>
  JSON.stringify(a || {}) === JSON.stringify(b || {});

// Storico undo/redo dell'editor (locale, cap 50): ogni modifica emessa
// spinge la configurazione precedente; annulla la ripristina e la emette.
function sbHistoryCreate() { return { undo: [], redo: [] }; }
function sbHistoryPush(history, previous, next) {
  if (sbSameConfig(previous, next)) return history;
  history.undo.push(previous);
  if (history.undo.length > 50) history.undo.shift();
  history.redo = [];
  return history;
}
function sbHistoryUndo(history, current) {
  if (!history.undo.length) return null;
  const previous = history.undo.pop();
  history.redo.push(current);
  return previous;
}
function sbHistoryRedo(history, current) {
  if (!history.redo.length) return null;
  const next = history.redo.pop();
  history.undo.push(current);
  return next;
}

class SmartBasketCardEditor extends SBBase {
  constructor() {
    super();
    if (this.attachShadow) this.attachShadow({ mode: "open" });
    this._config = {};
    this._history = sbHistoryCreate();
    this._status = "";
    this._pasteOpen = false;
  }
  setConfig(config) {
    const next = { ...(config || {}) };
    // Lovelace può richiamare setConfig con la config appena emessa da
    // noi: non ricostruire il form (perderebbe focus) né lo storico.
    if (this._rendered && sbSameConfig(next, this._config)) return;
    this._config = next;
    this._render();
  }
  set hass(hass) {
    this._hass = hass;
    const form = this.shadowRoot?.querySelector("ha-form");
    if (form) form.hass = hass;
  }
  _emitRaw(config) {
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", {
      detail: { config }, bubbles: true, composed: true,
    }));
  }
  _emit(data, { recordHistory = true } = {}) {
    const config = sbCleanConfig(this._schemaKey, { ...this._config, ...data });
    if (sbSameConfig(config, this._config)) return;
    if (recordHistory) sbHistoryPush(this._history, this._config, config);
    this._emitRaw(config);
    this._syncToolbar();
  }
  _applyExternal(config) {
    // Incolla/undo/redo: la config arriva già completa (chiavi complesse
    // incluse), va emessa com'è senza pulizia dei campi dell'editor.
    if (sbSameConfig(config, this._config)) return;
    sbHistoryPush(this._history, this._config, config);
    this._emitRaw({ ...config });
    this._render();
  }
  _undo() {
    const previous = sbHistoryUndo(this._history, this._config);
    if (!previous) return;
    this._status = "Modifica annullata.";
    this._emitRaw({ ...previous });
    this._render();
  }
  _redo() {
    const next = sbHistoryRedo(this._history, this._config);
    if (!next) return;
    this._status = "Modifica ripristinata.";
    this._emitRaw({ ...next });
    this._render();
  }
  async _copy() {
    const text = sbSerializeConfig(this._config);
    try {
      await navigator.clipboard.writeText(text);
      this._status = "Configurazione copiata (JSON completo).";
    } catch (e) {
      // Clipboard negata (permessi/contesto): mostra il JSON da copiare a mano.
      this._pasteOpen = true;
      this._pasteText = text;
      this._status = "Copia automatica non riuscita: copia il JSON qui sotto.";
    }
    this._render();
  }
  async _paste() {
    let text = "";
    try { text = await navigator.clipboard.readText(); } catch (e) { /* sotto */ }
    if (text && text.trim()) { this._applyPasted(text); return; }
    this._pasteOpen = true;
    this._status = "Incolla qui sotto il JSON della configurazione, poi Applica.";
    this._render();
  }
  _applyPasted(text) {
    const expected = SB_CARD_TYPES;
    const result = sbParsePastedConfig(text, expected);
    if (!result.ok) {
      this._status = "⚠️ " + result.error;
      this._pasteOpen = true;
      this._pasteText = text;
      this._render();
      return;
    }
    this._pasteOpen = false;
    this._status = "Configurazione incollata applicata (annulla per tornare indietro).";
    this._applyExternal(result.config);
  }
  _syncToolbar() {
    const root = this.shadowRoot;
    if (!root) return;
    const undo = root.querySelector("#sbUndo");
    const redo = root.querySelector("#sbRedo");
    if (undo) undo.disabled = !this._history.undo.length;
    if (redo) redo.disabled = !this._history.redo.length;
    const status = root.querySelector("#sbStatus");
    if (status) status.textContent = this._status || "";
  }
  _render() {
    if (!this.shadowRoot) return;
    this._rendered = true;
    const schema = SB_SCHEMAS[this._schemaKey];
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;box-sizing:border-box}
      .note{border-left:3px solid #fbbf24;background:rgba(251,191,36,.10);
        border-radius:0 14px 14px 0;padding:10px 12px;margin:0 0 14px;
        font-size:13px;line-height:1.45;color:var(--primary-text-color,#f5f5f5)}
      .tools{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 8px}
      .tools button{border:0;cursor:pointer;border-radius:999px;
        padding:9px 14px;font:inherit;font-size:13px;font-weight:700;
        background:var(--secondary-background-color,#232527);
        color:var(--primary-text-color,#f5f5f5)}
      .tools button:active{transform:scale(.96)}
      .tools button:disabled{opacity:.4;cursor:default;transform:none}
      .tools button.primary{background:linear-gradient(120deg,#1f4e5f,#2f4f74 55%,#4b3f6e);color:#fff}
      .status{min-height:18px;font-size:13px;margin:0 2px 12px;
        color:var(--secondary-text-color,#a8adb3)}
      .paste{margin:0 0 14px}
      .paste textarea{width:100%;box-sizing:border-box;min-height:130px;
        border:1px solid var(--divider-color,rgba(255,255,255,.09));border-radius:12px;
        padding:11px 12px;font:12.5px ui-monospace,Menlo,Consolas,monospace;
        background:#141516;
        color:var(--primary-text-color,#f5f5f5);resize:vertical}
      .paste .row{display:flex;gap:8px;margin-top:8px}
      .paste .row button{border:0;cursor:pointer;border-radius:999px;
        padding:9px 16px;font:inherit;font-size:13px;font-weight:700;
        background:var(--secondary-background-color,#232527);
        color:var(--primary-text-color,#f5f5f5)}
      .paste .row button.primary{background:linear-gradient(120deg,#1f4e5f,#2f4f74 55%,#4b3f6e);color:#fff}
      .field{margin:0 0 12px}
      .field label{display:block;font-size:13px;font-weight:600;margin:0 0 5px;
        color:var(--primary-text-color,#f5f5f5)}
      .field input[type=text],.field input[type=number],.field select{
        width:100%;box-sizing:border-box;border:1px solid var(--divider-color,rgba(255,255,255,.09));
        border-radius:12px;padding:10px 12px;font:inherit;font-size:14px;
        background:#141516;
        color:var(--primary-text-color,#f5f5f5)}
      .field.check{display:flex;align-items:center;gap:10px}
      .field.check label{margin:0}
      .field.check input{width:20px;height:20px;accent-color:#2f5f73;flex:none}
      .paste textarea:focus,.field input:focus,.field select:focus{border-color:#4a7d8f;outline:none}
    </style>
    <div class="tools" role="toolbar" aria-label="Configurazione">
      <button type="button" id="sbUndo" ${this._history.undo.length ? "" : "disabled"}>↩️ Annulla modifica</button>
      <button type="button" id="sbRedo" ${this._history.redo.length ? "" : "disabled"}>↪️ Ripeti</button>
      <button type="button" id="sbCopy">📋 Copia configurazione</button>
      <button type="button" id="sbPaste">📥 Incolla configurazione</button>
    </div>
    <p class="status" id="sbStatus" role="status">${sbEsc(this._status || "")}</p>
    ${this._pasteOpen ? `<div class="paste">
      <textarea id="sbPasteText" aria-label="JSON configurazione"
        placeholder='{"type": "${sbEsc(this._expectedType || schema.cardType || "")}", ...}'>${sbEsc(this._pasteText || "")}</textarea>
      <div class="row">
        <button type="button" class="primary" id="sbPasteApply">Applica incollato</button>
        <button type="button" id="sbPasteClose">Chiudi</button>
      </div></div>` : ""}
    <p class="note">${sbEsc(schema.note)}</p><div id="form"></div>`;
    const q = s => this.shadowRoot.querySelector(s);
    q("#sbUndo").addEventListener("click", () => this._undo());
    q("#sbRedo").addEventListener("click", () => this._redo());
    q("#sbCopy").addEventListener("click", () => this._copy());
    q("#sbPaste").addEventListener("click", () => this._paste());
    q("#sbPasteApply")?.addEventListener("click", () =>
      this._applyPasted(q("#sbPasteText").value));
    q("#sbPasteClose")?.addEventListener("click", () => {
      this._pasteOpen = false; this._pasteText = ""; this._render();
    });
    this.onkeydown = ev => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") {
        ev.preventDefault();
        if (ev.shiftKey) this._redo(); else this._undo();
      }
    };
    const host = q("#form");
    const data = sbEditorData(this._schemaKey, this._config);
    if (typeof customElements !== "undefined" && customElements.get("ha-form")) {
      const form = document.createElement("ha-form");
      form.hass = this._hass;
      form.data = data;
      form.schema = schema.fields;
      form.computeLabel = field => field.label || field.name;
      form.addEventListener("value-changed", ev => this._emit(ev.detail.value));
      host.appendChild(form);
      return;
    }
    // Fallback senza ha-form: campi semplici, stessa pulizia in uscita.
    host.innerHTML = schema.fields.map(field => {
      const value = data[field.name];
      if (field.selector?.boolean)
        return `<div class="field check"><input type="checkbox" data-name="${field.name}"
          ${value ? "checked" : ""}><label>${sbEsc(field.label)}</label></div>`;
      if (field.selector?.select)
        return `<div class="field"><label>${sbEsc(field.label)}</label>
          <select data-name="${field.name}">${field.selector.select.options.map(o =>
            `<option value="${sbEsc(o.value)}" ${String(value ?? "") === o.value ? "selected" : ""}>${sbEsc(o.label)}</option>`).join("")}</select></div>`;
      const type = field.selector?.number ? "number" : "text";
      const shown = Array.isArray(value) ? value.join(", ") : (value ?? "");
      return `<div class="field"><label>${sbEsc(field.label)}</label>
        <input type="${type}" data-name="${field.name}" value="${sbEsc(shown)}"></div>`;
    }).join("");
    host.querySelectorAll("[data-name]").forEach(el =>
      el.addEventListener("change", () => {
        const next = { ...data };
        host.querySelectorAll("[data-name]").forEach(input => {
          next[input.dataset.name] = input.type === "checkbox" ? input.checked
            : input.type === "number" && input.value !== "" ? Number(input.value)
            : input.value;
        });
        this._emit(next);
      }));
    if (typeof customElements !== "undefined" && customElements.whenDefined)
      customElements.whenDefined("ha-form").then(() => {
        if (this.isConnected) this._render();
      }).catch(() => {});
  }
}


class SmartBasketCardEditorElement extends SmartBasketCardEditor {
  constructor() {
    super();
    this._schemaKey = "shopping";
    this._expectedType = "custom:smart-basket-card";
  }
}
try {
  if (typeof customElements !== "undefined" &&
      !customElements.get("smart-basket-card-editor"))
    customElements.define("smart-basket-card-editor",
      SmartBasketCardEditorElement);
} catch (e) { /* già registrato */ }
// Alias legacy: se Jarvis Cards ha già registrato il suo editor shopping,
// resta quello finché la sua copia non viene rimossa.
try {
  if (typeof customElements !== "undefined" &&
      !customElements.get("jarvis-shopping-card-editor")) {
    class JarvisShoppingCardEditorAlias extends SmartBasketCardEditorElement {}
    customElements.define("jarvis-shopping-card-editor",
      JarvisShoppingCardEditorAlias);
  }
} catch (e) { /* già registrato */ }

// Esposto per i test fuori da HA (pulizia config, copia/incolla, undo).
globalThis.SmartBasketCardEditorLogic = {
  schemas: SB_SCHEMAS, cardTypes: SB_CARD_TYPES,
  cleanConfig: sbCleanConfig, editorData: sbEditorData,
  serializeConfig: sbSerializeConfig, parsePastedConfig: sbParsePastedConfig,
  sameConfig: sbSameConfig, historyCreate: sbHistoryCreate,
  historyPush: sbHistoryPush, historyUndo: sbHistoryUndo,
  historyRedo: sbHistoryRedo,
};
