"""Test migrazione dati da Jarvis Cards: fusione, conflitti, storico."""

import pathlib
import sys
import unittest

_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "custom_components" / "smart_basket"))

from migration import clean_data, has_data, merge_legacy  # noqa: E402

NOW = "2026-12-19T10:00:00+00:00"
# Codici fittizi di test, mai carte reali.
LEGACY = {
    "associations": {
        "latte": {"name": "Latte", "icon": "🥛", "category": "Latte & Formaggi"},
        "pane": {"name": "Pane", "icon": "🍞", "category": "Panetteria"},
    },
    "history": {
        "latte": {"name": "Latte", "purchases": [NOW], "added": []},
    },
    "barcodes": {"3017624010701": {"name": "Prodotto Esempio"}},
    "loyalty_cards": {
        "card-esempio-1": {
            "id": "card-esempio-1", "store": "Negozio Esempio",
            "code": "0000 0000 0001", "visibility": "family",
            "format": "code_128", "icon": "🛒", "color": "#1f9d66",
            "owner_id": "user-a",
        }
    },
}


class MigrationTest(unittest.TestCase):
    def test_import_into_empty(self):
        merged, imported = merge_legacy(clean_data(None), clean_data(LEGACY))
        self.assertEqual(imported["associations"], 2)
        self.assertEqual(imported["history"], 1)
        self.assertEqual(imported["barcodes"], 1)
        self.assertEqual(imported["loyalty_cards"], 1)
        self.assertTrue(has_data(merged))

    def test_current_wins_and_history_unions(self):
        current = clean_data({
            "associations": {
                "latte": {"name": "Latte", "icon": "🧴",
                          "category": "Casa"}},
            "history": {"latte": {"name": "Latte",
                                  "purchases": ["2026-12-20T10:00:00+00:00"],
                                  "added": [NOW]}},
        })
        merged, imported = merge_legacy(current, clean_data(LEGACY))
        self.assertEqual(merged["associations"]["latte"]["icon"], "🧴")
        self.assertEqual(imported["associations"], 1)  # solo Pane
        self.assertEqual(len(merged["history"]["latte"]["purchases"]), 2)
        self.assertEqual(len(merged["history"]["latte"]["added"]), 1)

    def test_malformed_legacy_ignored(self):
        self.assertFalse(has_data(clean_data({"associations": "nope"})))
        self.assertFalse(has_data(clean_data(None)))


if __name__ == "__main__":
    unittest.main()
