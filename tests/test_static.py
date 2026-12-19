"""Test statici: card+alias, editor, versioni, nessun default personale."""

import json
import pathlib
import re
import unittest

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_COMP = _ROOT / "custom_components" / "smart_basket"
_FRONTEND = _COMP / "frontend"


class StaticTest(unittest.TestCase):
    def test_card_alias_editor_stub(self):
        card = (_FRONTEND / "smart-basket-card.js").read_text()
        editor = (_FRONTEND / "smart-basket-editor.js").read_text()
        self.assertIn('customElements.define("smart-basket-card"', card)
        self.assertIn('customElements.define("jarvis-shopping-card"', card)
        self.assertIn('document.createElement("smart-basket-card-editor")', card)
        self.assertIn("static getStubConfig", card)
        self.assertIn('"smart-basket-card-editor"', editor)
        self.assertIn('"jarvis-shopping-card-editor"', editor)

    def test_websocket_namespaces_and_migration(self):
        ws = (_COMP / "websocket.py").read_text()
        self.assertIn('STORAGE_KEY = "smart_basket.data"', ws)
        self.assertIn('LEGACY_STORAGE_KEY = "jarvis_cards.shopping_associations"', ws)
        self.assertIn('COMMAND_PREFIXES = ("smart_basket", "jarvis_cards")', ws)
        self.assertIn("migrated_from_jarvis_cards", ws)

    def test_versions_aligned(self):
        manifest = json.loads((_COMP / "manifest.json").read_text())
        const = (_COMP / "const.py").read_text()
        version = re.search(r'VERSION = "([^"]+)"', const).group(1)
        self.assertEqual(manifest["domain"], "smart_basket")
        self.assertEqual(manifest["name"], "Smart Basket")
        self.assertEqual(manifest["version"], version)
        self.assertTrue((_ROOT / f"RELEASE-{version}.md").exists())
        for path in _FRONTEND.glob("*.js"):
            self.assertIn(f'"/smart_basket/{path.name}"', const, path.name)

    def test_no_personal_defaults(self):
        joined = "\n".join(
            p.read_text() for p in _FRONTEND.glob("*.js"))
        self.assertNotIn("todo.casa", joined)
        self.assertIsNone(re.search(r"notify_services?\s*[:=][^\n]*famiglia", joined))
        card = (_FRONTEND / "smart-basket-card.js").read_text()
        self.assertIn("this._config.barcode_lookup===true", card)
        self.assertIn('"smart_basket/loyalty_cards/get"', card)


if __name__ == "__main__":
    unittest.main()
