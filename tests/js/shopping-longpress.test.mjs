import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const src = readFileSync(
  path.join(root, "custom_components/smart_basket/frontend/smart-basket-card.js"),
  "utf8",
);
// Estrae il vero _bindTiles dalla card e lo esegue su elementi finti:
// niente copia della logica nel test.
const start = src.indexOf("  _bindTiles(){");
const end = src.indexOf("\n  // Modale opzioni articolo", start);
assert.ok(start >= 0 && end > start, "_bindTiles non trovato");
const method = src.slice(start, end).trim();

class FakeEl {
  constructor(uid) {
    this.dataset = { uid };
    this.handlers = {};
    this.classList = {
      _s: new Set(),
      add(c) { this._s.add(c); },
      remove(c) { this._s.delete(c); },
    };
    this.captured = null;
  }
  addEventListener(ev, fn) { (this.handlers[ev] ||= []).push(fn); }
  setPointerCapture(id) { this.captured = id; }
  fire(ev, e = {}) {
    for (const fn of this.handlers[ev] || []) fn({ preventDefault() {}, ...e });
  }
}

function setup() {
  const el = new FakeEl("u1");
  const calls = [];
  const card = {
    _items: [{ uid: "u1", summary: "Philadelphia" }],
    shadowRoot: { querySelectorAll: () => [el] },
    _options: (item) => calls.push(["options", item.summary]),
    _toggle: (item) => calls.push(["toggle", item.summary]),
  };
  // eslint-disable-next-line no-new-func
  card._bindTiles = new Function(`return function ${method.replace("_bindTiles", "_bindTiles")}`)();
  card._bindTiles();
  return { el, calls };
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 1) Pressione lunga: apre opzioni, click successivo non commuta.
{
  const { el, calls } = setup();
  el.fire("pointerdown", { pointerId: 1, clientX: 10, clientY: 10, button: 0 });
  assert.equal(el.captured, 1);
  el.fire("pointerleave", { pointerId: 1 }); // scale :active / bordo: non cancella
  await sleep(560);
  el.fire("pointerup", { pointerId: 1 });
  el.fire("click");
  assert.deepEqual(calls, [["options", "Philadelphia"]]);
}
// 2) Android: contextmenu + pointercancel prima del timer apre comunque.
{
  const { el, calls } = setup();
  el.fire("pointerdown", { pointerId: 2, clientX: 10, clientY: 10, button: 0 });
  el.fire("contextmenu");
  el.fire("pointercancel", { pointerId: 2 });
  el.fire("click");
  assert.deepEqual(calls, [["options", "Philadelphia"]]);
}
// 3) Tocco corto: commuta, niente opzioni.
{
  const { el, calls } = setup();
  el.fire("pointerdown", { pointerId: 3, clientX: 10, clientY: 10, button: 0 });
  await sleep(80);
  el.fire("pointerup", { pointerId: 3 });
  el.fire("click");
  await sleep(560);
  assert.deepEqual(calls, [["toggle", "Philadelphia"]]);
}
// 4) Scroll (movimento > soglia): niente opzioni ne' toggle da long-press.
{
  const { el, calls } = setup();
  el.fire("pointerdown", { pointerId: 4, clientX: 10, clientY: 10, button: 0 });
  el.fire("pointermove", { pointerId: 4, clientX: 10, clientY: 40 });
  await sleep(560);
  assert.deepEqual(calls, []);
}
console.log("shopping-longpress: ok");
