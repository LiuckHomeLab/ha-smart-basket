"""Associazioni icona/categoria prodotti spesa: logica pura, testabile.

Nessun import Home Assistant qui: validazione e normalizzazione restano
verificabili fuori da HA (tests/test_shopping_associations.py). Lo storage
vero (Store HA) e i comandi websocket stanno in websocket.py.

Modello salvato:
    {"associations": {<nome normalizzato>: {
        "name": "Viakal", "icon": "🧴+✨", "category": "Casa",
        "color": "#26a69a", "catalog_name": "Pulizia bagno" | None,
        "updated_by": "<user_id>", "updated_at": "<iso>"}}}

Nessun default personale: le associazioni nascono solo da scelte/apprendimento
in card e sono condivise da tutti gli utenti autenticati dell'istanza.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# Categorie del catalogo in smart-basket-card.js (13) + "Tuoi articoli".
CATEGORIES = (
    "Frutta & Verdura",
    "Panetteria",
    "Latte & Formaggi",
    "Carne & Pesce",
    "Ingredienti & Spezie",
    "Piatti Pronti & Surgelati",
    "Pasta, Riso & Cereali",
    "Snack & Dolci",
    "Bevande",
    "Casa",
    "Bellezza & Igiene",
    "Animali",
    "Fai da te & Giardino",
    "Tuoi articoli",
)

MAX_ASSOCIATIONS = 500
MAX_NAME_LEN = 80
MAX_ICON_LEN = 24
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
# Icona: emoji/simboli, con eventuale mini-badge separato da "+".
# Niente markup, URL o caratteri di controllo: finisce in innerHTML escapato,
# ma la validazione lato server non deve fidarsi della card.
_ICON_BAD = re.compile(r"[<>&\"'`/\\]|https?:|[\x00-\x1f\x7f]")


class AssociationError(ValueError):
    """Payload associazione non valido."""


def normalize_name(name: Any) -> str:
    """Chiave normalizzata, stessa regola jsNorm della card."""
    text = unicodedata.normalize("NFD", str(name or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("'", " ").replace("’", " ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def validate_association(payload: Any) -> tuple[str, dict[str, Any]]:
    """Valida un payload in arrivo dalla card. Ritorna (chiave, record)."""
    if not isinstance(payload, dict):
        raise AssociationError("payload non valido")
    name = str(payload.get("name") or "").strip()
    key = normalize_name(name)
    if not key:
        raise AssociationError("name richiesto")
    if len(name) > MAX_NAME_LEN:
        raise AssociationError("name troppo lungo")
    icon = str(payload.get("icon") or "").strip()
    if not icon or len(icon) > MAX_ICON_LEN or _ICON_BAD.search(icon):
        raise AssociationError("icon non valida")
    category = str(payload.get("category") or "").strip()
    if category not in CATEGORIES:
        raise AssociationError("category non valida")
    color = str(payload.get("color") or "").strip()
    if color and not _COLOR_RE.match(color):
        raise AssociationError("color non valido")
    catalog_name = payload.get("catalog_name")
    if catalog_name is not None:
        catalog_name = str(catalog_name).strip()[:MAX_NAME_LEN] or None
    record: dict[str, Any] = {
        "name": name,
        "icon": icon,
        "category": category,
        "color": color or None,
        "catalog_name": catalog_name,
    }
    return key, record


def clean_stored(data: Any) -> dict[str, dict[str, Any]]:
    """Ripulisce i dati letti dallo Store: scarta record malformati."""
    if not isinstance(data, dict):
        return {}
    raw = data.get("associations")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for key, record in raw.items():
        if len(cleaned) >= MAX_ASSOCIATIONS:
            break
        try:
            valid_key, valid = validate_association(record)
        except AssociationError:
            continue
        if valid_key != key:
            continue
        for meta in ("updated_by", "updated_at"):
            if isinstance(record, dict) and isinstance(record.get(meta), str):
                valid[meta] = record[meta][:64]
        cleaned[key] = valid
    return cleaned


def upsert(
    associations: dict[str, dict[str, Any]],
    payload: Any,
    *,
    updated_by: str | None,
    updated_at: str,
) -> dict[str, dict[str, Any]]:
    """Inserisce/aggiorna un'associazione. Ritorna il record salvato."""
    key, record = validate_association(payload)
    if key not in associations and len(associations) >= MAX_ASSOCIATIONS:
        raise AssociationError("limite associazioni raggiunto")
    record["updated_by"] = updated_by
    record["updated_at"] = updated_at
    associations[key] = record
    return record
