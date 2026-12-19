import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const src = readFileSync(
  path.join(root, "custom_components/smart_basket/frontend/smart-basket-card.js"),
  "utf8",
);

// Solo selettore prodotto: niente input testuale emoji; loyalty invariata.
assert.doesNotMatch(src, /id="optIcon"/);
assert.doesNotMatch(src, /#optIcon"/);
assert.match(src, /id="loyIcon"/);
for (const marker of [
  'id="optSuggestedIcons"',
  'id="optIconChips"',
  'class="optIconPanel"',
  'id="optIconGrid"',
  'id="optIconDots"',
  'id="optIconMore"',
  ".optIconPanel{height:172px",
  ".slice(0,6)",
  ".slice(this._optIconPage*18,(this._optIconPage+1)*18)",
]) {
  assert.ok(src.includes(marker), `selettore icone: manca ${marker}`);
}

const start = src.indexOf("const JS_ICON_GROUPS=");
const end = src.indexOf("\nclass SmartBasketCard", start);
assert.ok(start >= 0 && end > start);
// eslint-disable-next-line no-new-func
const { groups, groupFor, suggested } = new Function(`
  ${src.slice(start, end)}
  return { groups: JS_ICON_GROUPS, groupFor: jsIconGroupFor,
           suggested: jsSuggestedIcons };
`)();

assert.deepEqual(Object.keys(groups), [
  "Frutta", "Verdura", "Latticini", "Carne e pesce",
  "Dispensa", "Casa", "Igiene", "Animali",
]);
for (const [name, icons] of Object.entries(groups)) {
  assert.ok(icons.length >= 7, `${name}: troppo poche icone`);
  assert.equal(new Set(icons).size, icons.length, `${name}: duplicati`);
}

// Banana: gruppo Frutta e banana tra le consigliate, massimo sei.
const bananaPred = { icon: "🍌", section: "Frutta & Verdura" };
assert.equal(groupFor("Tuoi articoli", bananaPred), "Frutta");
const bananaSuggested = suggested("🛒", bananaPred, "Frutta");
assert.equal(bananaSuggested.length, 6);
assert.equal(bananaSuggested[0], "🍌");

// Verdura distinta dalla frutta; categorie note mappate sul gruppo giusto.
assert.equal(
  groupFor("Frutta & Verdura", { icon: "🍅", section: "Frutta & Verdura" }),
  "Verdura",
);
assert.equal(groupFor("Latte & Formaggi", null), "Latticini");
assert.equal(groupFor("Animali", null), "Animali");
assert.equal(groupFor("Tuoi articoli", null), "Casa");

// Icona personalizzata già salvata: resta prima tra le consigliate.
assert.equal(suggested("🍎+⭐", bananaPred, "Frutta")[0], "🍎+⭐");
assert.ok(suggested("🍎+⭐", bananaPred, "Frutta").length <= 6);

console.log("shopping-icon-selector: ok");
