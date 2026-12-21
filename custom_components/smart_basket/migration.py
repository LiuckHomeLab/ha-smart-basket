"""Migrazione non distruttiva dei dati shopping da Jarvis Cards.

Lo Store legacy (``jarvis_cards.shopping_associations``) non viene mai
modificato né cancellato: Smart Basket lo legge una volta, fonde i dati
nel proprio Store e registra un marcatore, così cancellazioni successive
in Smart Basket non vengono "resuscitate" a ogni riavvio. In caso di
conflitto vince sempre il dato già presente in Smart Basket; lo storico
acquisti viene unito per timestamp.
"""

from __future__ import annotations

from typing import Any

try:  # package Home Assistant
    from .loyalty_cards import clean_loyalty_cards
    from .shopping_associations import clean_stored
    from .shopping_cart import clean_shopping_carts
    from .shopping_history import clean_barcodes, clean_history
except ImportError:  # test standalone fuori da HA
    from loyalty_cards import clean_loyalty_cards  # type: ignore[no-redef]
    from shopping_associations import clean_stored  # type: ignore[no-redef]
    from shopping_cart import clean_shopping_carts  # type: ignore[no-redef]
    from shopping_history import clean_barcodes, clean_history  # type: ignore[no-redef]

SECTIONS = ("associations", "history", "barcodes", "loyalty_cards", "shopping_carts")


def clean_data(raw: Any) -> dict[str, dict[str, Any]]:
    """Normalizza un payload Store (Smart Basket o legacy) in sezioni pulite."""
    return {
        "associations": clean_stored(raw),
        "history": clean_history(raw),
        "barcodes": clean_barcodes(raw),
        "loyalty_cards": clean_loyalty_cards(raw),
        "shopping_carts": clean_shopping_carts(raw),
    }


def has_data(data: dict[str, dict[str, Any]]) -> bool:
    # shopping_carts esclusa: è stato vivo Smart Basket, mai un motivo per
    # far partire la migrazione legacy.
    return any(data.get(section) for section in SECTIONS if section != "shopping_carts")


def merge_legacy(
    current: dict[str, dict[str, Any]],
    legacy: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """Fonde ``legacy`` in ``current`` (current vince); ritorna conteggi importati."""
    merged: dict[str, dict[str, Any]] = {}
    imported: dict[str, int] = {}

    for section in ("associations", "barcodes", "loyalty_cards"):
        combined = {**legacy.get(section, {}), **current.get(section, {})}
        merged[section] = combined
        imported[section] = len(combined) - len(current.get(section, {}))

    history: dict[str, Any] = {}
    for key in set(legacy.get("history", {})) | set(current.get("history", {})):
        old = legacy.get("history", {}).get(key) or {}
        new = current.get("history", {}).get(key) or {}
        history[key] = {
            "name": new.get("name") or old.get("name") or key,
            "purchases": sorted(
                set(old.get("purchases") or []) | set(new.get("purchases") or [])
            ),
            "added": sorted(
                set(old.get("added") or []) | set(new.get("added") or [])
            ),
        }
    merged["history"] = history
    imported["history"] = len(history) - len(current.get("history", {}))
    # Le sessioni carrello sono stato vivo, non storico da importare: da
    # Jarvis Cards non arrivano e una sessione "active" legacy sarebbe
    # stantia. Si conserva solo quella corrente di Smart Basket.
    merged["shopping_carts"] = current.get("shopping_carts", {})
    imported["shopping_carts"] = 0
    return merged, imported
