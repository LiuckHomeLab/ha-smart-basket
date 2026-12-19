import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const src = readFileSync(
  path.join(root, "custom_components/smart_basket/frontend/smart-basket-card.js"),
  "utf8",
);

// Sezione dedicata: nella lista resta solo il pulsante, griglia e aggiungi
// vivono nella sheet separata.
const cardEnd = src.indexOf("</ha-card>");
assert.ok(cardEnd > 0);
const shoppingCard = src.slice(src.indexOf("<ha-card>"), cardEnd);
assert.match(shoppingCard, /id="openLoyalty"/);
assert.match(shoppingCard, /id="loyaltyBtnCount"/);
assert.doesNotMatch(shoppingCard, /id="loyaltyGrid"|id="loyAdd"|id="loyaltySection"/);
assert.match(src, /class="sheet loyaltySheet" id="loyaltySheet"/);
assert.match(src, /id="closeLoyalty"/);
assert.match(src, /_openLoyaltySection\(\)/);
assert.match(src, /_closeLoyaltySection\(\)/);

// Parità v0.3.35: griglia, form, scansione/import/manuale, vista cassa.
for (const marker of [
  "loyalChip",
  "Personale",
  "Famiglia",
  "✎ Modifica",
  "_loyaltyDeleteArm",
  "Confermi? Elimina",
  "_startLoyaltyScan",
  "_importLoyaltyImage",
  "loyPreview",
  "loyImageResults",
  "loyManualBtn",
  "loyFormatSel",
  "loyColorGrid",
  "loyVisRow",
  "loyBarcode",
  "loyQr",
  "loyFullCode",
  "wakeLock",
  "Contrasto massimo",
]) {
  assert.ok(src.includes(marker), `funzione mancante: ${marker}`);
}

// Icone preselezionabili del render + emoji personalizzata e anteprima.
const iconBlock = src.match(/q\("#loyIconGrid"\)\.innerHTML=\s*\[([^\]]+)\]/s);
assert.ok(iconBlock, "griglia icone non trovata");
const icons = [...iconBlock[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
assert.equal(icons.length, 18);
assert.ok(icons.includes("💳") && icons.includes("🛒") && icons.includes("✈️"));
assert.match(src, /id="loyIconGrid"/);
assert.match(src, /aria-label="Icona personalizzata"/);
assert.match(src, /id="loyLivePreview"/);
assert.match(src, /_syncLoyaltyForm\(\)/);

// Regressione salvataggio: l'id carta viaggia come card_id, mai come id
// della richiesta websocket HA.
assert.match(src, /payload\.card_id=this\._loyaltyEdit\.id/);
assert.match(src, /loyalty_cards\/delete",card_id:card\.id/);
assert.doesNotMatch(src, /payload\.id=this\._loyaltyEdit\.id/);

// Etichette formato mostrate in griglia/anteprima.
const start = src.indexOf("  _loyaltyFormatLabel(format){");
const end = src.indexOf("\n  _openLoyaltySection(){", start);
assert.ok(start >= 0 && end > start);
const method = src.slice(start, end).trim();
// eslint-disable-next-line no-new-func
const label = new Function(`return function ${method}`)();
assert.equal(label("auto"), "Barcode + QR");
assert.equal(label("qr_code"), "QR");
assert.equal(label("ean_13"), "EAN-13");
assert.equal(label("sconosciuto"), "Barcode + QR");

console.log("shopping-loyalty-section: ok");
