"""Storico acquisti e codici a barre della lista spesa: logica pura.

Nessun import Home Assistant: validazione/normalizzazione testabili fuori
da HA (tests/test_shopping_history.py). Storage e websocket in websocket.py,
nello stesso Store delle associazioni icona/categoria.

Modello salvato (accanto a "associations"):
    {"history": {<nome normalizzato>: {
        "name": "Latte", "purchases": ["<iso>", ...],
        "added": ["<iso>", ...], "updated_at": "<iso>"}},
     "barcodes": {<codice>: {"name": "Latte", "updated_by": ..., 
                             "updated_at": "<iso>"}}}

Onestà dei dati: lo storico nasce solo da eventi osservati dalla card
(tocco "comprato" / aggiunta). Gli "Ultimi acquisti" già presenti nella
lista todo non hanno data e NON vengono retrodatati: la previsione di
esaurimento parte da zero e dichiara la confidenza in base agli acquisti
osservati. Nessun default personale.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

try:  # dentro HA è un package; nei test fuori da HA si carica da file
    from .shopping_associations import AssociationError, normalize_name
except ImportError:  # pragma: no cover
    from shopping_associations import AssociationError, normalize_name  # type: ignore[no-redef]

MAX_HISTORY_PRODUCTS = 500
MAX_EVENTS_PER_PRODUCT = 60
MAX_BARCODES = 500
MAX_NAME_LEN = 80
EVENTS = ("purchased", "added")
# EAN-8/13, UPC-A/E, GTIN-14 numerici; Code 128 alfanumerico breve.
_BARCODE_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z-]{5,31}$")


def normalize_barcode(code: Any) -> str:
    """Codice pulito (spazi rimossi, maiuscolo) o stringa vuota se invalido."""
    text = re.sub(r"\s+", "", str(code or "")).upper()
    if not _BARCODE_RE.match(text):
        return ""
    # Un codice tutto numerico deve avere una lunghezza GTIN plausibile.
    if text.isdigit() and len(text) not in (8, 12, 13, 14):
        return ""
    return text


def _clean_timestamps(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for value in raw:
        if not isinstance(value, str):
            continue
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            continue
        out.append(parsed.isoformat(timespec="seconds"))
    out.sort()
    return out[-MAX_EVENTS_PER_PRODUCT:]


def clean_history(data: Any) -> dict[str, dict[str, Any]]:
    """Ripulisce lo storico letto dallo Store: scarta record malformati."""
    if not isinstance(data, dict):
        return {}
    raw = data.get("history")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for key, record in raw.items():
        if len(cleaned) >= MAX_HISTORY_PRODUCTS:
            break
        if not isinstance(record, dict):
            continue
        name = str(record.get("name") or "").strip()
        if not name or len(name) > MAX_NAME_LEN or normalize_name(name) != key:
            continue
        purchases = _clean_timestamps(record.get("purchases"))
        added = _clean_timestamps(record.get("added"))
        if not purchases and not added:
            continue
        cleaned[key] = {"name": name, "purchases": purchases, "added": added}
        if isinstance(record.get("updated_at"), str):
            cleaned[key]["updated_at"] = record["updated_at"][:64]
    return cleaned


def clean_barcodes(data: Any) -> dict[str, dict[str, Any]]:
    """Ripulisce le associazioni codice->prodotto lette dallo Store."""
    if not isinstance(data, dict):
        return {}
    raw = data.get("barcodes")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for code, record in raw.items():
        if len(cleaned) >= MAX_BARCODES:
            break
        if normalize_barcode(code) != code or not isinstance(record, dict):
            continue
        name = str(record.get("name") or "").strip()
        if not name or len(name) > MAX_NAME_LEN or not normalize_name(name):
            continue
        entry: dict[str, Any] = {"name": name}
        for meta in ("updated_by", "updated_at"):
            if isinstance(record.get(meta), str):
                entry[meta] = record[meta][:64]
        cleaned[code] = entry
    return cleaned


def record_event(
    history: dict[str, dict[str, Any]],
    payload: Any,
    *,
    occurred_at: str,
) -> dict[str, Any]:
    """Registra un acquisto/aggiunta osservata. Ritorna il record prodotto.

    Il timestamp lo mette il server (occurred_at): la card non può
    retrodatare lo storico.
    """
    if not isinstance(payload, dict):
        raise AssociationError("payload non valido")
    name = str(payload.get("name") or "").strip()
    key = normalize_name(name)
    if not key or len(name) > MAX_NAME_LEN:
        raise AssociationError("name non valido")
    event = str(payload.get("event") or "purchased")
    if event not in EVENTS:
        raise AssociationError("event non valido")
    record = history.get(key)
    if record is None:
        if len(history) >= MAX_HISTORY_PRODUCTS:
            raise AssociationError("limite storico raggiunto")
        record = {"name": name, "purchases": [], "added": []}
        history[key] = record
    record["name"] = name
    bucket = record["purchases" if event == "purchased" else "added"]
    # Doppio tocco ravvicinato sullo stesso articolo: un solo evento.
    if bucket and bucket[-1] == occurred_at:
        return record
    bucket.append(occurred_at)
    del bucket[:-MAX_EVENTS_PER_PRODUCT]
    record["updated_at"] = occurred_at
    return record


def set_barcode(
    barcodes: dict[str, dict[str, Any]],
    payload: Any,
    *,
    updated_by: str | None,
    updated_at: str,
) -> tuple[str, dict[str, Any]]:
    """Associa un codice a barre a un prodotto. Ritorna (codice, record)."""
    if not isinstance(payload, dict):
        raise AssociationError("payload non valido")
    code = normalize_barcode(payload.get("code"))
    if not code:
        raise AssociationError("code non valido")
    name = str(payload.get("name") or "").strip()
    if not normalize_name(name) or len(name) > MAX_NAME_LEN:
        raise AssociationError("name non valido")
    if code not in barcodes and len(barcodes) >= MAX_BARCODES:
        raise AssociationError("limite codici raggiunto")
    record = {"name": name, "updated_by": updated_by, "updated_at": updated_at}
    barcodes[code] = record
    return code, record
