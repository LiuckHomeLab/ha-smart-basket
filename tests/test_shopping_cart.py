"""Test sessioni carrello: start/toggle/finish/cancel, limiti, clean."""

import pathlib
import sys
import unittest

_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "custom_components" / "smart_basket"))

from migration import clean_data, has_data, merge_legacy  # noqa: E402
from shopping_cart import (  # noqa: E402
    MAX_CART_ITEMS,
    MAX_CART_SESSIONS,
    CartError,
    cancel_session,
    clean_shopping_carts,
    finish_session,
    get_session,
    start_session,
    toggle_item,
)

NOW = "2026-12-21T10:00:00+00:00"
LATER = "2026-12-21T10:05:00+00:00"
ENTITY = "todo.spesa"
ITEMS = [
    {"uid": "uid-latte", "summary": "Latte"},
    {"summary": "Pane"},  # integrazione todo senza uid: chiave summary
]


def started():
    carts = {}
    session = start_session(
        carts, {"entity_id": ENTITY, "items": ITEMS}, user_id="user-a", now=NOW
    )
    return carts, session


class StartTest(unittest.TestCase):
    def test_start_active_snapshot_out_of_cart(self):
        carts, session = started()
        self.assertEqual(session["status"], "active")
        self.assertEqual(session["entity_id"], ENTITY)
        self.assertEqual(session["started_by"], "user-a")
        self.assertEqual(
            [(i["uid"], i["summary"], i["in_cart"]) for i in session["items"]],
            [("uid-latte", "Latte", False), (None, "Pane", False)],
        )
        self.assertEqual(get_session(carts, ENTITY), session)
        self.assertIsNone(get_session(carts, "todo.altra"))

    def test_start_without_items(self):
        carts = {}
        session = start_session(carts, {"entity_id": ENTITY}, user_id=None, now=NOW)
        self.assertEqual(session["items"], [])

    def test_restart_keeps_cart_and_merges_new_items(self):
        carts, _ = started()
        toggle_item(
            carts,
            {"entity_id": ENTITY, "uid": "uid-latte", "summary": "Latte"},
            user_id="user-a",
            now=NOW,
        )
        # Seconda persona apre la card: stessa sessione, carrello intatto,
        # articolo aggiunto nel frattempo integrato fuori carrello.
        session = start_session(
            carts,
            {"entity_id": ENTITY, "items": ITEMS + [{"summary": "Uova"}]},
            user_id="user-b",
            now=LATER,
        )
        by_summary = {i["summary"]: i["in_cart"] for i in session["items"]}
        self.assertEqual(by_summary, {"Latte": True, "Pane": False, "Uova": False})
        self.assertEqual(session["started_by"], "user-a")
        self.assertEqual(len(carts), 1)

    def test_entity_must_be_todo(self):
        for bad in ("light.cucina", "todo.", "todo.Spesa", "", None, 42):
            with self.assertRaises(CartError, msg=repr(bad)):
                start_session({}, {"entity_id": bad}, user_id=None, now=NOW)

    def test_session_limit(self):
        carts = {}
        for n in range(MAX_CART_SESSIONS):
            start_session(
                carts, {"entity_id": f"todo.lista_{n}"}, user_id=None, now=NOW
            )
        with self.assertRaises(CartError):
            start_session(carts, {"entity_id": "todo.una_di_piu"}, user_id=None, now=NOW)
        # Riavviare una sessione esistente resta possibile a limite pieno.
        start_session(carts, {"entity_id": "todo.lista_0"}, user_id=None, now=LATER)

    def test_snapshot_validation_atomic(self):
        carts, _ = started()
        with self.assertRaises(CartError):
            start_session(
                carts,
                {"entity_id": ENTITY, "items": [{"summary": "Uova"}, {"summary": ""}]},
                user_id=None,
                now=LATER,
            )
        summaries = [i["summary"] for i in carts[ENTITY]["items"]]
        self.assertEqual(summaries, ["Latte", "Pane"])  # niente merge parziale

    def test_item_limit(self):
        too_many = [{"summary": f"Articolo {n}"} for n in range(MAX_CART_ITEMS + 1)]
        with self.assertRaises(CartError):
            start_session(
                {}, {"entity_id": ENTITY, "items": too_many}, user_id=None, now=NOW
            )


class ToggleTest(unittest.TestCase):
    def test_toggle_by_uid_and_summary(self):
        carts, _ = started()
        session = toggle_item(
            carts,
            {"entity_id": ENTITY, "uid": "uid-latte", "summary": "Latte"},
            user_id="user-b",
            now=LATER,
        )
        latte = session["items"][0]
        self.assertTrue(latte["in_cart"])
        self.assertEqual(latte["updated_by"], "user-b")
        self.assertEqual(latte["updated_at"], LATER)
        session = toggle_item(
            carts, {"entity_id": ENTITY, "summary": "Pane"}, user_id=None, now=LATER
        )
        self.assertTrue(session["items"][1]["in_cart"])
        # Secondo tocco senza in_cart esplicito: fuori dal carrello.
        session = toggle_item(
            carts, {"entity_id": ENTITY, "summary": "Pane"}, user_id=None, now=LATER
        )
        self.assertFalse(session["items"][1]["in_cart"])

    def test_explicit_in_cart_idempotent(self):
        carts, _ = started()
        for _ in range(2):
            session = toggle_item(
                carts,
                {"entity_id": ENTITY, "summary": "Pane", "in_cart": True},
                user_id=None,
                now=NOW,
            )
        self.assertTrue(session["items"][1]["in_cart"])

    def test_toggle_unknown_item_inserts_it(self):
        carts, _ = started()
        session = toggle_item(
            carts, {"entity_id": ENTITY, "summary": "Uova"}, user_id=None, now=LATER
        )
        uova = session["items"][-1]
        self.assertEqual((uova["uid"], uova["in_cart"]), (None, True))

    def test_toggle_without_session_raises(self):
        with self.assertRaises(CartError):
            toggle_item(
                {}, {"entity_id": ENTITY, "summary": "Pane"}, user_id=None, now=NOW
            )

    def test_toggle_validation(self):
        carts, _ = started()
        for payload in (
            {"entity_id": ENTITY, "summary": ""},
            {"entity_id": ENTITY, "summary": "x" * 256},
            {"entity_id": ENTITY, "summary": "Pane", "in_cart": "si"},
            {"entity_id": "sensor.x", "summary": "Pane"},
            {"entity_id": ENTITY, "summary": "Pane", "uid": "u" * 129},
        ):
            with self.assertRaises(CartError, msg=repr(payload)):
                toggle_item(carts, payload, user_id=None, now=NOW)


class FinishCancelTest(unittest.TestCase):
    def test_finish_returns_in_cart_and_closes(self):
        carts, _ = started()
        toggle_item(
            carts,
            {"entity_id": ENTITY, "uid": "uid-latte", "summary": "Latte"},
            user_id=None,
            now=NOW,
        )
        result = finish_session(carts, ENTITY)
        self.assertEqual(
            result,
            {"entity_id": ENTITY, "items": [{"uid": "uid-latte", "summary": "Latte"}]},
        )
        self.assertEqual(carts, {})
        self.assertIsNone(get_session(carts, ENTITY))
        # Secondo finish: errore, gli articoli non vengono ridati.
        with self.assertRaises(CartError):
            finish_session(carts, ENTITY)

    def test_finish_empty_cart_closes(self):
        carts, _ = started()
        self.assertEqual(finish_session(carts, ENTITY)["items"], [])
        self.assertEqual(carts, {})

    def test_cancel_discards_and_is_idempotent(self):
        carts, _ = started()
        toggle_item(
            carts, {"entity_id": ENTITY, "summary": "Pane"}, user_id=None, now=NOW
        )
        self.assertTrue(cancel_session(carts, ENTITY))
        self.assertEqual(carts, {})
        self.assertFalse(cancel_session(carts, ENTITY))


class CleanTest(unittest.TestCase):
    def test_clean_roundtrip(self):
        carts, _ = started()
        toggle_item(
            carts, {"entity_id": ENTITY, "summary": "Pane"}, user_id="user-a", now=NOW
        )
        cleaned = clean_shopping_carts({"shopping_carts": carts})
        self.assertEqual(cleaned, carts)

    def test_clean_drops_malformed(self):
        raw = {
            "shopping_carts": {
                ENTITY: {
                    "entity_id": ENTITY,
                    "status": "active",
                    "items": [
                        {"uid": "u1", "summary": "Latte", "in_cart": True},
                        {"uid": "u1", "summary": "Latte bis", "in_cart": True},
                        {"summary": ""},
                        "non-un-dict",
                        {"summary": "Pane", "in_cart": "yes"},
                    ],
                },
                "todo.chiusa": {"status": "finished", "items": []},
                "light.cucina": {"status": "active", "items": []},
                "todo.rotta": "nope",
            }
        }
        cleaned = clean_shopping_carts(raw)
        self.assertEqual(list(cleaned), [ENTITY])
        items = cleaned[ENTITY]["items"]
        self.assertEqual(
            [(i["summary"], i["in_cart"]) for i in items],
            [("Latte", True), ("Pane", False)],
        )
        self.assertEqual(clean_shopping_carts(None), {})
        self.assertEqual(clean_shopping_carts({"shopping_carts": []}), {})

    def test_clean_data_section_and_legacy_merge(self):
        carts, _ = started()
        data = clean_data({"shopping_carts": carts})
        self.assertEqual(data["shopping_carts"], carts)
        # La migrazione legacy conserva la sessione corrente, non ne importa.
        merged, imported = merge_legacy(data, clean_data({"shopping_carts": carts}))
        self.assertEqual(merged["shopping_carts"], carts)
        self.assertEqual(imported["shopping_carts"], 0)
        # Una sessione da sola non fa partire la migrazione legacy.
        self.assertFalse(has_data(data))


class WebsocketStaticTest(unittest.TestCase):
    def test_cart_commands_smart_basket_only(self):
        ws = (
            _ROOT / "custom_components" / "smart_basket" / "websocket.py"
        ).read_text()
        for suffix in ("get", "start", "toggle", "finish", "cancel"):
            self.assertIn(f'"shopping_cart/{suffix}"', ws)
        self.assertIn("_CART_COMMANDS", ws)
        self.assertIn('f"smart_basket/{suffix}"', ws)


if __name__ == "__main__":
    unittest.main()
