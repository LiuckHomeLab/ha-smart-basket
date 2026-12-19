"""Carte fedeltà della card spesa: logica pura e permessi.

Nessun import Home Assistant: validazione, visibilità e mutazioni sono
testabili fuori da HA. Storage e websocket stanno in websocket.py, nello
stesso Store delle associazioni/storico spesa (chiave storica, dati vecchi
senza "loyalty_cards" restano validi).

Modello salvato:
    {"loyalty_cards": {<id>: {
        "id": ..., "store": "Negozio", "code": "...",
        "format": "code_128" | "ean_13" | "ean_8" | "upc_a" | "upc_e" |
                  "code_39" | "qr_code" | "auto",
        "icon": "💳", "color": "#7c5cff",
        "visibility": "family" | "personal",
        "owner_id": "<user id HA>", "created_by": ..., "updated_by": ...,
        "created_at": "<iso>", "updated_at": "<iso>"}}}

Permessi (applicati lato server, mai fidandosi della card):
- "family": visibile a ogni utente autenticato dell'istanza; modificabile
  dagli utenti autenticati (è una carta di casa condivisa apposta), ma
  eliminabile solo da chi l'ha creata o da un amministratore, e solo
  creatore/admin può renderla personale (niente furto di carta condivisa).
- "personal": visibile, modificabile ed eliminabile SOLO dal proprietario,
  nemmeno da un amministratore tramite questi comandi. Chi la rende
  famiglia la condivide consapevolmente.
Nessuna carta di default: lo Store parte vuoto.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

try:  # dentro HA è un package; nei test fuori da HA si carica da file
    from .shopping_associations import AssociationError
except ImportError:  # pragma: no cover
    from shopping_associations import AssociationError  # type: ignore[no-redef]

MAX_CARDS = 200
MAX_STORE_LEN = 80
MAX_CODE_LEN = 256
VISIBILITIES = ("family", "personal")
FORMATS = (
    "auto",
    "code_128",
    "ean_13",
    "ean_8",
    "upc_a",
    "upc_e",
    "code_39",
    "qr_code",
)
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID_RE = re.compile(r"^[0-9a-zA-Z-]{8,64}$")
# Codice carta: stampabile, niente caratteri di controllo. Gli spazi
# interni restano (alcune carte li mostrano raggruppati) ma vengono
# compattati; per barcode/QR la card genera dal codice salvato.
_CODE_RE = re.compile(r"^[^\x00-\x1f\x7f]+$")


def _clean_text(value: Any, *, max_len: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:max_len]


def clean_code(value: Any) -> str:
    """Codice pulito o stringa vuota se non valido."""
    text = str(value or "").strip()
    text = re.sub(r"[ \t]+", " ", text)
    if not (3 <= len(text) <= MAX_CODE_LEN):
        return ""
    if not _CODE_RE.match(text):
        return ""
    return text


def _clean_record(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    card_id = str(raw.get("id") or "")
    store = _clean_text(raw.get("store"), max_len=MAX_STORE_LEN)
    code = clean_code(raw.get("code"))
    visibility = raw.get("visibility")
    owner_id = raw.get("owner_id")
    if not _ID_RE.match(card_id) or not store or not code:
        return None
    if visibility not in VISIBILITIES or not isinstance(owner_id, str) or not owner_id:
        return None
    fmt = raw.get("format") if raw.get("format") in FORMATS else "auto"
    icon = _clean_text(raw.get("icon"), max_len=16) or "💳"
    color = raw.get("color") if isinstance(raw.get("color"), str) else ""
    if not _COLOR_RE.match(color):
        color = "#7c5cff"
    record: dict[str, Any] = {
        "id": card_id,
        "store": store,
        "code": code,
        "format": fmt,
        "icon": icon,
        "color": color,
        "visibility": visibility,
        "owner_id": owner_id,
    }
    for meta in ("created_by", "updated_by", "created_at", "updated_at"):
        if isinstance(raw.get(meta), str):
            record[meta] = raw[meta][:64]
    return record


def clean_loyalty_cards(data: Any) -> dict[str, dict[str, Any]]:
    """Ripulisce le carte lette dallo Store: scarta record malformati."""
    if not isinstance(data, dict):
        return {}
    raw = data.get("loyalty_cards")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for card_id, record in raw.items():
        if len(cleaned) >= MAX_CARDS:
            break
        entry = _clean_record(record)
        if entry is None or entry["id"] != card_id:
            continue
        cleaned[card_id] = entry
    return cleaned


def can_view(record: dict[str, Any], user_id: str | None) -> bool:
    if record.get("visibility") == "family":
        return user_id is not None
    return bool(user_id) and record.get("owner_id") == user_id


def visible_cards(
    cards: dict[str, dict[str, Any]], user_id: str | None
) -> list[dict[str, Any]]:
    """Carte visibili all'utente, ordinate per negozio."""
    out = [dict(r) for r in cards.values() if can_view(r, user_id)]
    out.sort(key=lambda r: (str(r["store"]).lower(), str(r["id"])))
    return out


def upsert_card(
    cards: dict[str, dict[str, Any]],
    payload: Any,
    *,
    user_id: str | None,
    is_admin: bool,
    updated_at: str,
) -> dict[str, Any]:
    """Crea o aggiorna una carta applicando i permessi lato server."""
    if not user_id:
        raise AssociationError("utente non autenticato")
    if not isinstance(payload, dict):
        raise AssociationError("payload non valido")
    store = _clean_text(payload.get("store"), max_len=MAX_STORE_LEN)
    code = clean_code(payload.get("code"))
    if not store:
        raise AssociationError("store richiesto")
    if not code:
        raise AssociationError("code non valido")
    visibility = payload.get("visibility") or "family"
    if visibility not in VISIBILITIES:
        raise AssociationError("visibility non valida")
    fmt = payload.get("format") or "auto"
    if fmt not in FORMATS:
        raise AssociationError("format non valido")
    icon = _clean_text(payload.get("icon"), max_len=16) or "💳"
    color = payload.get("color") if isinstance(payload.get("color"), str) else ""
    if not _COLOR_RE.match(color):
        color = "#7c5cff"

    # "card_id" è il campo del protocollo websocket (in HA "id" è l'id
    # numerico della richiesta); "id" stringa resta accettato per i test
    # interni, un id numerico viene ignorato: è una nuova carta.
    raw_id = payload.get("card_id", payload.get("id"))
    card_id = raw_id if isinstance(raw_id, str) else ""
    existing = cards.get(card_id) if card_id else None
    if card_id and existing is None:
        raise AssociationError("carta non trovata")
    if existing is not None:
        if not can_view(existing, user_id):
            # Non rivelare l'esistenza di una carta personale altrui.
            raise AssociationError("carta non trovata")
        if existing["visibility"] == "personal" and existing["owner_id"] != user_id:
            raise AssociationError("carta non trovata")
        if (
            existing["visibility"] == "family"
            and visibility == "personal"
            and existing["owner_id"] != user_id
            and not is_admin
        ):
            raise AssociationError(
                "solo chi ha creato la carta condivisa può renderla personale"
            )
        record = dict(existing)
        record.update(
            store=store,
            code=code,
            format=fmt,
            icon=icon,
            color=color,
            visibility=visibility,
            updated_by=user_id,
            updated_at=updated_at,
        )
        # Il proprietario resta il creatore anche se un familiare modifica
        # una carta condivisa: serve per eliminazione/privatizzazione.
        cards[card_id] = record
        return dict(record)

    if len(cards) >= MAX_CARDS:
        raise AssociationError("limite carte raggiunto")
    card_id = uuid.uuid4().hex
    record = {
        "id": card_id,
        "store": store,
        "code": code,
        "format": fmt,
        "icon": icon,
        "color": color,
        "visibility": visibility,
        "owner_id": user_id,
        "created_by": user_id,
        "updated_by": user_id,
        "created_at": updated_at,
        "updated_at": updated_at,
    }
    cards[card_id] = record
    return dict(record)


def delete_card(
    cards: dict[str, dict[str, Any]],
    card_id: Any,
    *,
    user_id: str | None,
    is_admin: bool,
) -> bool:
    """Elimina una carta se l'utente ne ha diritto."""
    if not user_id:
        raise AssociationError("utente non autenticato")
    key = str(card_id or "")
    record = cards.get(key)
    if record is None or not can_view(record, user_id):
        return False
    if record["visibility"] == "personal" and record["owner_id"] != user_id:
        return False
    if (
        record["visibility"] == "family"
        and record["owner_id"] != user_id
        and not is_admin
    ):
        raise AssociationError(
            "una carta condivisa la elimina chi l'ha creata o un amministratore"
        )
    del cards[key]
    return True
