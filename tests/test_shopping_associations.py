"""Test logica pura associazioni spesa (fuori da Home Assistant)."""

import importlib.util
import pathlib
import unittest

_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "custom_components"
    / "smart_basket"
    / "shopping_associations.py"
)
_spec = importlib.util.spec_from_file_location("shopping_associations", _PATH)
sa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sa)


class NormalizeTest(unittest.TestCase):
    def test_accents_apostrophes(self):
        self.assertEqual(sa.normalize_name("  Sciroppo d'Acero "), "sciroppo d acero")
        self.assertEqual(sa.normalize_name("Tè freddo"), "te freddo")
        self.assertEqual(sa.normalize_name(""), "")
        self.assertEqual(sa.normalize_name(None), "")


class ValidateTest(unittest.TestCase):
    def test_ok(self):
        key, record = sa.validate_association(
            {
                "name": "Viakal",
                "icon": "🧴+✨",
                "category": "Casa",
                "color": "#26a69a",
                "catalog_name": None,
            }
        )
        self.assertEqual(key, "viakal")
        self.assertEqual(record["category"], "Casa")

    def test_rejects(self):
        bad = [
            {"name": "", "icon": "🧴", "category": "Casa"},
            {"name": "x" * 81, "icon": "🧴", "category": "Casa"},
            {"name": "Viakal", "icon": "<script>", "category": "Casa"},
            {"name": "Viakal", "icon": "https://evil.example/x.png", "category": "Casa"},
            {"name": "Viakal", "icon": "🧴", "category": "Categoria inventata"},
            {"name": "Viakal", "icon": "🧴", "category": "Casa", "color": "red"},
            "non un dict",
        ]
        for payload in bad:
            with self.assertRaises(sa.AssociationError, msg=str(payload)):
                sa.validate_association(payload)


class StoreLogicTest(unittest.TestCase):
    def test_upsert_and_clean(self):
        associations = {}
        record = sa.upsert(
            associations,
            {"name": "Fruttini", "icon": "🍎+🥣", "category": "Snack & Dolci"},
            updated_by="user-1",
            updated_at="2026-12-19T06:00:00+00:00",
        )
        self.assertEqual(record["updated_by"], "user-1")
        cleaned = sa.clean_stored(
            {
                "associations": {
                    **associations,
                    "rotto": {"name": "Rotto", "icon": "<b>", "category": "Casa"},
                    "chiave-sbagliata": {
                        "name": "Latte",
                        "icon": "🥛",
                        "category": "Latte & Formaggi",
                    },
                }
            }
        )
        self.assertEqual(list(cleaned), ["fruttini"])
        self.assertEqual(sa.clean_stored(None), {})
        self.assertEqual(sa.clean_stored({"associations": []}), {})

    def test_cap(self):
        associations = {
            f"prodotto {i}": {
                "name": f"Prodotto {i}",
                "icon": "🛒",
                "category": "Casa",
            }
            for i in range(sa.MAX_ASSOCIATIONS)
        }
        with self.assertRaises(sa.AssociationError):
            sa.upsert(
                associations,
                {"name": "Nuovo", "icon": "🛒", "category": "Casa"},
                updated_by=None,
                updated_at="2026-12-19T06:00:00+00:00",
            )
        # Aggiornare un esistente resta possibile anche a tetto raggiunto.
        sa.upsert(
            associations,
            {"name": "Prodotto 0", "icon": "🧴", "category": "Casa"},
            updated_by=None,
            updated_at="2026-12-19T06:00:00+00:00",
        )


if __name__ == "__main__":
    unittest.main()
