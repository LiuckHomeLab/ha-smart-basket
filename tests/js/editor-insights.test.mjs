// Test JS fuori da HA: editor Smart Basket e insights spesa.
// Eseguire: node --test "tests/js/*.test.mjs"
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const frontend = path.join(root, "custom_components/smart_basket/frontend");

globalThis.HTMLElement = class {};
eval(readFileSync(path.join(frontend, "smart-basket-editor.js"), "utf8"));
const E = globalThis.SmartBasketCardEditorLogic;
eval(readFileSync(path.join(frontend, "smart-basket-insights.js"), "utf8"));
const I = globalThis.SmartBasketInsights;

test("editor: schema, pulizia, nessun default notify", () => {
  assert.equal(E.schemas.shopping.cardType, "custom:smart-basket-card");
  const cleaned = E.cleanConfig("shopping", {
    type: "custom:jarvis-shopping-card", entity: "todo.esempio",
    notify_service: "", show_recurring: true, barcode_lookup: false,
    notify_services: ["notify.esempio"],
  });
  assert.equal(cleaned.type, "custom:jarvis-shopping-card"); // legacy preservato
  assert.equal("notify_service" in cleaned, false);
  assert.equal("show_recurring" in cleaned, false);
  assert.equal("barcode_lookup" in cleaned, false);
  assert.deepEqual(cleaned.notify_services, ["notify.esempio"]);
});

test("incolla: accetta type nuovo e legacy, rifiuta altre card", () => {
  for (const type of E.cardTypes) {
    const ok = E.parsePastedConfig(
      JSON.stringify({ type, entity: "todo.esempio" }), E.cardTypes);
    assert.equal(ok.ok, true, type);
  }
  const wrong = E.parsePastedConfig(
    '{"type":"custom:jarvis-room-card"}', E.cardTypes);
  assert.equal(wrong.ok, false);
});

test("undo/redo editor", () => {
  const h = E.historyCreate();
  E.historyPush(h, { name: "A" }, { name: "B" });
  assert.deepEqual(E.historyUndo(h, { name: "B" }), { name: "A" });
  assert.deepEqual(E.historyRedo(h, { name: "A" }), { name: "B" });
});

const DAY = 86400000;
const now = Date.parse("2026-12-19T08:00:00Z");
const daysAgo = n => new Date(now - n * DAY).toISOString();

test("previsione: confidenza dichiarata, niente date inventate", () => {
  assert.equal(I.forecast([], now).confidence, "insufficiente");
  assert.equal(I.forecast([daysAgo(14), daysAgo(7)], now).predictedAt, null);
  const regular = I.forecast(
    [daysAgo(35), daysAgo(28), daysAgo(21), daysAgo(14), daysAgo(7)], now);
  assert.equal(regular.confidence, "alta");
  assert.equal(regular.intervalDays, 7);
});

test("ricorrenti e barcode capability onesta", () => {
  const history = { latte: { name: "Latte", added: [],
    purchases: [daysAgo(28), daysAgo(21), daysAgo(14), daysAgo(7)] } };
  const items = I.recurring(history, ["Formaggio"], [], now, 8);
  assert.equal(items[0].name, "Latte");
  assert.equal(I.normalizeBarcode("3017 6240 10701"), "3017624010701");
  const iosLike = I.barcodeCapability({ isSecureContext: true,
    navigator: { mediaDevices: { getUserMedia() {} } } });
  assert.equal(iosLike.scan, false);
});
