"""Test carte fedeltà: validazione e permessi famiglia/personale."""

import pathlib
import sys
import unittest

_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(
    0, str(_ROOT / "custom_components" / "smart_basket"))

from loyalty_cards import (  # noqa: E402
    clean_loyalty_cards,
    delete_card,
    upsert_card,
    visible_cards,
)
from shopping_associations import AssociationError  # noqa: E402

NOW = "2026-12-19T10:00:00+00:00"
# Codici fittizi di test, mai carte reali.
FAKE = "0000 0000 0001"


def make(cards, user="user-a", admin=False, **over):
    payload = {"store": "Negozio Esempio", "code": FAKE,
               "visibility": "family", "format": "code_128",
               "icon": "🛒", "color": "#1f9d66"}
    payload.update(over)
    return upsert_card(cards, payload, user_id=user, is_admin=admin,
                       updated_at=NOW)


class LoyaltyCardsTest(unittest.TestCase):
    def test_family_visible_to_all_personal_only_owner(self):
        cards = {}
        fam = make(cards)
        per = make(cards, visibility="personal", store="Farmacia Esempio")
        self.assertEqual(
            {c["id"] for c in visible_cards(cards, "user-a")},
            {fam["id"], per["id"]})
        self.assertEqual(
            [c["id"] for c in visible_cards(cards, "user-b")], [fam["id"]])
        self.assertEqual(visible_cards(cards, None), [])

    def test_personal_not_editable_or_deletable_by_others_or_admin(self):
        cards = {}
        per = make(cards, visibility="personal")
        with self.assertRaises(AssociationError):
            make(cards, user="user-b", id=per["id"], store="Altro")
        with self.assertRaises(AssociationError):
            make(cards, user="admin", admin=True, id=per["id"], store="Altro")
        self.assertFalse(delete_card(cards, per["id"], user_id="user-b",
                                     is_admin=False))
        self.assertFalse(delete_card(cards, per["id"], user_id="admin",
                                     is_admin=True))
        self.assertTrue(delete_card(cards, per["id"], user_id="user-a",
                                    is_admin=False))

    def test_family_editable_but_delete_and_privatize_restricted(self):
        cards = {}
        fam = make(cards)
        edited = make(cards, user="user-b", id=fam["id"],
                      store="Negozio Rinominato")
        self.assertEqual(edited["store"], "Negozio Rinominato")
        self.assertEqual(edited["owner_id"], "user-a")  # creatore resta
        with self.assertRaises(AssociationError):
            make(cards, user="user-b", id=fam["id"], visibility="personal")
        with self.assertRaises(AssociationError):
            delete_card(cards, fam["id"], user_id="user-b", is_admin=False)
        self.assertTrue(delete_card(cards, fam["id"], user_id="admin",
                                    is_admin=True))

    def test_owner_can_share_personal_card(self):
        cards = {}
        per = make(cards, visibility="personal")
        shared = make(cards, id=per["id"], visibility="family")
        self.assertEqual(shared["visibility"], "family")
        self.assertEqual(len(visible_cards(cards, "user-b")), 1)

    def test_validation(self):
        cards = {}
        for bad in ({"store": ""}, {"code": "ab"}, {"code": "x" * 300},
                    {"visibility": "tutti"}, {"format": "pdf417"}):
            with self.assertRaises(AssociationError, msg=str(bad)):
                make(cards, **bad)
        with self.assertRaises(AssociationError):
            make(cards, user=None)
        # Colore/icona non validi: normalizzati, non salvati grezzi.
        rec = make(cards, color="red;evil", icon="")
        self.assertEqual(rec["color"], "#7c5cff")
        self.assertEqual(rec["icon"], "💳")

    def test_websocket_request_id_is_not_card_id(self):
        # Regressione 0.3.35: in HA "id" è l'id numerico della richiesta
        # websocket (es. 61); lo schema lo rifiutava come id carta.
        cards = {}
        rec = make(cards, id=61)
        self.assertTrue(rec["id"])
        self.assertNotEqual(rec["id"], "61")
        edited = make(cards, card_id=rec["id"], store="Negozio Modificato")
        self.assertEqual(edited["id"], rec["id"])
        self.assertEqual(len(cards), 1)

    def test_clean_stored_drops_malformed(self):
        cards = {}
        good = make(cards)
        raw = {"loyalty_cards": {
            good["id"]: good,
            "bad1": {"id": "bad1", "store": "X"},
            "bad2": "nope",
            "mismatch": {**good, "id": "altro-id-lungo"},
        }}
        cleaned = clean_loyalty_cards(raw)
        self.assertEqual(list(cleaned), [good["id"]])
        self.assertEqual(clean_loyalty_cards({"associations": {}}), {})
        self.assertEqual(clean_loyalty_cards(None), {})


if __name__ == "__main__":
    unittest.main()
