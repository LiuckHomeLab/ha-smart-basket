"""Test API interna phone_api (Habix Shortcuts), fuori da Home Assistant."""

import copy
import importlib.util
import pathlib
import sys
import types
import unittest

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_PKG = _ROOT / "custom_components" / "smart_basket"
sys.path.insert(0, str(_PKG))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _PKG / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_load("const")
sa = _load("shopping_associations")
sh = _load("shopping_history")
pa = _load("phone_api")

T1 = "2026-12-01T08:00:00+00:00"
T2 = "2026-12-08T08:00:00+00:00"
T3 = "2026-12-15T08:00:00+00:00"


class ParseValidateTest(unittest.TestCase):
    def test_parse_description(self):
        self.assertEqual(pa.parse_description("×2 · kg"), (2, "kg"))
        self.assertEqual(pa.parse_description("×12 · conf."), (12, "conf."))
        self.assertEqual(pa.parse_description("x3"), (3, ""))
        self.assertEqual(pa.parse_description("×2 · senza lattosio"), (2, ""))
        self.assertEqual(pa.parse_description("kg"), (1, "kg"))
        self.assertEqual(pa.parse_description(""), (1, ""))
        self.assertEqual(pa.parse_description(None), (1, ""))
        self.assertEqual(pa.parse_description("nota libera"), (1, ""))

    def test_build_description(self):
        self.assertEqual(pa.build_description(2, "kg"), "×2 · kg")
        self.assertEqual(pa.build_description(1, "kg"), "×1 · kg")
        self.assertEqual(pa.build_description(3, ""), "×3")
        self.assertIsNone(pa.build_description(1, ""))

    def test_validate_ok(self):
        self.assertEqual(pa.validate_add_input("  Latte  intero ", 2, "KG"),
                         ("Latte intero", 2, "kg"))
        self.assertEqual(pa.validate_add_input("Uova", "1", "conf"),
                         ("Uova", 1, "conf."))
        self.assertEqual(pa.validate_add_input("Pane"), ("Pane", 1, ""))

    def test_validate_errors_italian(self):
        for args in [("", 1, ""), ("   ", 1, ""), ("!!!", 1, ""),
                     ("x" * 81, 1, ""), ("Latte", 0, ""), ("Latte", 100, ""),
                     ("Latte", "due", ""), ("Latte", True, ""),
                     ("Latte", 1, "litri")]:
            with self.assertRaises(ValueError, msg=str(args)) as ctx:
                pa.validate_add_input(*args)
            self.assertTrue(str(ctx.exception), args)


class SuggestionsRecentTest(unittest.TestCase):
    def setUp(self):
        self.history = {
            "latte": {"name": "Latte", "purchases": [T1, T2], "added": [T3]},
            "pane": {"name": "Pane", "purchases": [T1], "added": []},
            "uova": {"name": "Uova", "purchases": [], "added": [T2]},
        }
        self.associations = {
            "latte": {"name": "Latte", "category": "Latte & Formaggi"},
            "detersivo": {"name": "Detersivo", "category": "Casa"},
        }
        self.items = [
            {"summary": "Latte", "status": "needs_action",
             "description": "×2 · l"},
            {"summary": "Caffè", "status": "needs_action", "description": ""},
            {"summary": "Pane", "status": "completed", "description": ""},
        ]

    def test_suggestions_ranking_dedup_sources(self):
        out = pa.build_suggestions("", self.history, self.associations,
                                   self.items)
        # Storico per frequenza/recenza, poi associazioni, poi lista;
        # Latte una sola volta (storico), categoria dall'associazione.
        self.assertEqual(
            [(s["name"], s["source"]) for s in out],
            [("Latte", "history"), ("Uova", "history"),
             ("Pane", "history"), ("Detersivo", "association"),
             ("Caffè", "list")])
        self.assertEqual(out[0]["category"], "Latte & Formaggi")
        self.assertIsNone(out[1]["category"])

    def test_suggestions_filter_normalized_and_max(self):
        out = pa.build_suggestions("caff", self.history,
                                   self.associations, self.items)
        self.assertEqual([s["name"] for s in out], ["Caffè"])
        many = {f"prodotto {i}": {"name": f"Prodotto {i}",
                                  "purchases": [T1], "added": []}
                for i in range(20)}
        self.assertEqual(len(pa.build_suggestions("prodotto", many, {}, [])),
                         8)

    def test_recent_from_history_then_fill(self):
        items = [
            {"summary": "Caffè", "status": "needs_action", "description": ""},
            {"summary": "Latte", "status": "needs_action",
             "description": "×2 · l"},
            {"summary": "Uova", "status": "needs_action",
             "description": "×6 · conf."},
            {"summary": "Pane", "status": "completed", "description": ""},
        ]
        out = pa.recent_items(items, self.history)
        # Ultime aggiunte in lista: Latte (T3), Uova (T2); completa Caffè.
        self.assertEqual(out, [
            {"name": "Latte", "quantity": 2, "unit": "l"},
            {"name": "Uova", "quantity": 6, "unit": "conf."},
            {"name": "Caffè", "quantity": 1, "unit": ""},
        ])
        # Senza storico: primi da prendere.
        self.assertEqual([r["name"] for r in pa.recent_items(items, {})],
                         ["Caffè", "Latte", "Uova"])


class FakeStore:
    def __init__(self, history=None, associations=None):
        self.data = {"history": history or {},
                     "associations": associations or {}}
        self.recorded = []

    async def async_load(self):
        return self.data

    async def async_record(self, payload):
        self.recorded.append(payload)
        return sh.record_event(self.data["history"], payload,
                               occurred_at=T3)


class FakeServices:
    def __init__(self, items):
        self.items = items
        self.calls = []
        self.fail = False

    async def async_call(self, domain, service, data=None, target=None,
                         blocking=False, return_response=False):
        self.calls.append((domain, service, copy.deepcopy(data)))
        if self.fail:
            raise RuntimeError("todo non raggiungibile")
        assert domain == "todo"
        if service == "get_items":
            entity_id = target["entity_id"]
            return {entity_id: {"items": copy.deepcopy(self.items)}}
        if service == "add_item":
            self.items.append({
                "summary": data["item"], "status": "needs_action",
                "description": data.get("description", ""),
                "uid": f"uid-{len(self.items)}"})
            return None
        if service == "update_item":
            for item in self.items:
                if data["item"] in (item.get("uid"), item["summary"]):
                    item["status"] = data.get("status", item["status"])
                    if "description" in data:
                        item["description"] = data["description"]
            return None
        raise AssertionError(service)


def make_api(options, items, history=None, associations=None):
    store = FakeStore(history, associations)
    services = FakeServices(items)
    hass = types.SimpleNamespace(
        config_entries=types.SimpleNamespace(
            async_entries=lambda domain: [
                types.SimpleNamespace(options=options)]),
        services=services)
    return pa.SmartBasketPhoneApi(hass, store), store, services


class PhoneApiTest(unittest.IsolatedAsyncioTestCase):
    async def test_summary(self):
        api, _, _ = make_api(
            {"entity": "todo.spesa", "title": "Spesa"},
            [{"summary": "Latte", "status": "needs_action",
              "description": "×2 · l"},
             {"summary": "Pane", "status": "completed", "description": ""}],
            history={"latte": {"name": "Latte", "purchases": [],
                               "added": [T2]}})
        summary = await api.async_summary()
        self.assertTrue(summary["available"])
        self.assertEqual(summary["entity_id"], "todo.spesa")
        self.assertEqual(summary["title"], "Spesa")
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["recent"],
                         [{"name": "Latte", "quantity": 2, "unit": "l"}])

    async def test_summary_not_configured_or_unreachable(self):
        api, _, _ = make_api({}, [])
        summary = await api.async_summary()
        self.assertFalse(summary["available"])
        self.assertIsNone(summary["entity_id"])
        self.assertEqual(summary["count"], 0)
        api, _, services = make_api({"entity": "todo.spesa"}, [])
        services.fail = True
        summary = await api.async_summary()
        self.assertFalse(summary["available"])
        self.assertEqual(summary["entity_id"], "todo.spesa")

    async def test_add_new_already_and_reactivate(self):
        items = [
            {"summary": "Latte", "status": "needs_action",
             "description": "", "uid": "u1"},
            {"summary": "Pane", "status": "completed",
             "description": "", "uid": "u2"},
        ]
        api, store, services = make_api(
            {"entity": "todo.spesa", "title": "Spesa"}, items)
        # Già in lista: nessun duplicato, nessuna chiamata add/update.
        summary = await api.async_add("latte", 2, "l", user_id="user-1")
        self.assertTrue(summary["already_present"])
        self.assertEqual(summary["count"], 1)
        self.assertEqual([c[1] for c in services.calls], ["get_items"])
        # Completato: riattivato con quantità/unità, storico registrato.
        summary = await api.async_add("Pane", 2, "conf.", user_id="user-1")
        self.assertFalse(summary["already_present"])
        self.assertEqual(summary["count"], 2)
        update = [c for c in services.calls if c[1] == "update_item"][0]
        self.assertEqual(update[2]["item"], "u2")
        self.assertEqual(update[2]["status"], "needs_action")
        self.assertEqual(update[2]["description"], "×2 · conf.")
        self.assertEqual(store.recorded[-1],
                         {"name": "Pane", "event": "added"})
        # Nuovo: add_item con description, recente in testa.
        summary = await api.async_add("Mele", 3, "kg")
        self.assertEqual(summary["count"], 3)
        add = [c for c in services.calls if c[1] == "add_item"][0]
        self.assertEqual(add[2], {"entity_id": "todo.spesa", "item": "Mele",
                                  "description": "×3 · kg"})
        self.assertEqual(summary["recent"][0],
                         {"name": "Mele", "quantity": 3, "unit": "kg"})
        # Quantità 1 senza unità: nessuna description inventata.
        await api.async_add("Sale")
        add = [c for c in services.calls if c[1] == "add_item"][-1]
        self.assertNotIn("description", add[2])

    async def test_add_errors(self):
        api, _, _ = make_api({}, [])
        with self.assertRaises(ValueError) as ctx:
            await api.async_add("Latte")
        self.assertIn("non configurata", str(ctx.exception))
        api, _, services = make_api({"entity": "todo.spesa"}, [])
        with self.assertRaises(ValueError):
            await api.async_add("Latte", 0)
        services.fail = True
        with self.assertRaises(ValueError) as ctx:
            await api.async_add("Latte")
        self.assertIn("non raggiungibile", str(ctx.exception))

    async def test_suggestions_via_api(self):
        api, _, _ = make_api(
            {"entity": "todo.spesa"},
            [{"summary": "Caffè", "status": "needs_action",
              "description": ""}],
            history={"latte": {"name": "Latte", "purchases": [T1],
                               "added": []}},
            associations={"latte": {"name": "Latte",
                                    "category": "Latte & Formaggi"}})
        out = await api.async_suggestions("la")
        self.assertEqual(out, [{"name": "Latte",
                                "category": "Latte & Formaggi",
                                "source": "history"}])
        # Senza lista configurata: storico/associazioni, niente "list".
        api, _, _ = make_api(
            {}, [{"summary": "Caffè", "status": "needs_action",
                  "description": ""}],
            history={"latte": {"name": "Latte", "purchases": [T1],
                               "added": []}})
        out = await api.async_suggestions("")
        self.assertEqual([s["source"] for s in out], ["history"])


if __name__ == "__main__":
    unittest.main()
