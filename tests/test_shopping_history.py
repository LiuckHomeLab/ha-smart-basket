"""Test logica pura storico acquisti / barcode (fuori da Home Assistant)."""

import importlib.util
import pathlib
import sys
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


sa = _load("shopping_associations")
sh = _load("shopping_history")

T1 = "2026-12-01T08:00:00+00:00"
T2 = "2026-12-08T08:00:00+00:00"


class BarcodeTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(sh.normalize_barcode(" 3017 6240 10701 "), "3017624010701")
        self.assertEqual(sh.normalize_barcode("12345678"), "12345678")
        self.assertEqual(sh.normalize_barcode("abc-1234"), "ABC-1234")
        for bad in ("", None, "12345", "123456789", "codice con spazi e simboli!!", "x"):
            self.assertEqual(sh.normalize_barcode(bad), "", msg=str(bad))

    def test_set_and_clean(self):
        barcodes = {}
        code, record = sh.set_barcode(
            barcodes, {"code": "3017624010701", "name": "Nutella"},
            updated_by="user-1", updated_at=T1)
        self.assertEqual(code, "3017624010701")
        self.assertEqual(record["name"], "Nutella")
        cleaned = sh.clean_barcodes({"barcodes": {
            **barcodes,
            "rotto": {"name": "X"},
            "12345678": {"name": ""},
            "87654321": "non un dict",
        }})
        self.assertEqual(list(cleaned), ["3017624010701"])
        with self.assertRaises(sa.AssociationError):
            sh.set_barcode({}, {"code": "12", "name": "X"},
                           updated_by=None, updated_at=T1)
        with self.assertRaises(sa.AssociationError):
            sh.set_barcode({}, {"code": "12345678", "name": "  "},
                           updated_by=None, updated_at=T1)


class HistoryTest(unittest.TestCase):
    def test_record_events(self):
        history = {}
        sh.record_event(history, {"name": "Latte", "event": "added"}, occurred_at=T1)
        record = sh.record_event(
            history, {"name": "Latte", "event": "purchased"}, occurred_at=T2)
        self.assertEqual(record["added"], [T1])
        self.assertEqual(record["purchases"], [T2])
        # Doppio evento stesso istante (doppio tocco): non duplica.
        sh.record_event(history, {"name": "latte", "event": "purchased"},
                        occurred_at=T2)
        self.assertEqual(history["latte"]["purchases"], [T2])

    def test_record_rejects(self):
        for payload in ({"name": "", "event": "purchased"},
                        {"name": "Latte", "event": "inventato"},
                        {"name": "x" * 81, "event": "added"},
                        "non un dict"):
            with self.assertRaises(sa.AssociationError, msg=str(payload)):
                sh.record_event({}, payload, occurred_at=T1)

    def test_clean_history(self):
        cleaned = sh.clean_history({"history": {
            "latte": {"name": "Latte",
                      "purchases": [T2, T1, "non-una-data", 42],
                      "added": []},
            "vuoto": {"name": "Vuoto", "purchases": [], "added": []},
            "chiave-sbagliata": {"name": "Pane", "purchases": [T1], "added": []},
            "rotto": "non un dict",
        }})
        self.assertEqual(list(cleaned), ["latte"])
        self.assertEqual(cleaned["latte"]["purchases"], [T1, T2])
        self.assertEqual(sh.clean_history(None), {})
        self.assertEqual(sh.clean_history({"history": []}), {})
        # Dati vecchi (solo associazioni): storico/barcode partono vuoti.
        self.assertEqual(sh.clean_history({"associations": {}}), {})
        self.assertEqual(sh.clean_barcodes({"associations": {}}), {})

    def test_caps(self):
        history = {}
        for i in range(sh.MAX_EVENTS_PER_PRODUCT + 5):
            sh.record_event(history, {"name": "Latte", "event": "purchased"},
                            occurred_at=f"2026-01-{(i % 28) + 1:02d}T{i // 28:02d}:00:00+00:00")
        self.assertEqual(len(history["latte"]["purchases"]),
                         sh.MAX_EVENTS_PER_PRODUCT)


if __name__ == "__main__":
    unittest.main()
