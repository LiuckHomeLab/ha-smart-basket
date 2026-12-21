"""Sessioni carrello della lista spesa: logica pura, testabile fuori da HA.

Nessun import Home Assistant: validazione e mutazioni stanno qui, Store e
websocket in websocket.py (stesso Store di associazioni/storico/fedeltà).

Idea: durante la spesa gli articoli messi nel carrello NON vengono subito
completati nella lista todo.* (restano "needs_action", così chi è a casa
vede ancora cosa manca e un ripensamento non sporca lo storico). La
sessione carrello è condivisa per entity_id: chiunque in casa la apre vede
e aggiorna la stessa sessione. Solo alla chiusura ("finish") la card
completa nella lista todo gli articoli nel carrello restituiti dal server;
"cancel" scarta la sessione senza toccare la lista.

Modello salvato:
    {"shopping_carts": {"todo.spesa": {
        "entity_id": "todo.spesa",
        "status": "active",
        "items": [{"uid": "<uid todo>" | None, "summary": "Latte",
                   "in_cart": true,
                   "updated_by": "<user id>" | None,
                   "updated_at": "<iso>" | None}],
        "started_by": "<user id>" | None,
        "started_at": "<iso>", "updated_at": "<iso>"}}}

Chiave articolo: ``uid`` se presente (alcune integrazioni todo lo espongono,
altre no), altrimenti ``summary``. Nello Store restano solo sessioni
"active": finish/cancel rimuovono la sessione. Nessun default personale.
"""

from __future__ import annotations

import copy
import re
from typing import Any

try:  # dentro HA è un package; nei test fuori da HA si carica da file
    from .shopping_associations import AssociationError
except ImportError:  # pragma: no cover
    from shopping_associations import AssociationError  # type: ignore[no-redef]

MAX_CART_SESSIONS = 20
MAX_CART_ITEMS = 500
MAX_SUMMARY_LEN = 255
MAX_UID_LEN = 128
STATUS_ACTIVE = "active"
_ENTITY_RE = re.compile(r"^todo\.[a-z0-9_]{1,64}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class CartError(AssociationError):
    """Payload/sessioni carrello non validi."""


def validate_entity_id(value: Any) -> str:
    """entity_id di una lista todo.* o CartError."""
    entity_id = str(value or "").strip()
    if not _ENTITY_RE.match(entity_id):
        raise CartError("entity_id deve essere una lista todo.*")
    return entity_id


def _clean_uid(value: Any) -> str | None:
    if value is None:
        return None
    uid = str(value).strip()
    if not uid:
        return None
    if len(uid) > MAX_UID_LEN or _CONTROL_RE.search(uid):
        raise CartError("uid non valido")
    return uid


def _clean_summary(value: Any) -> str:
    summary = re.sub(r"\s+", " ", str(value or "")).strip()
    if not summary or len(summary) > MAX_SUMMARY_LEN:
        raise CartError("summary non valido")
    if _CONTROL_RE.search(summary):
        raise CartError("summary non valido")
    return summary


def _item_key(uid: str | None, summary: str) -> tuple[str, str]:
    return ("uid", uid) if uid else ("summary", summary)


def _validate_item(raw: Any) -> tuple[str | None, str]:
    if not isinstance(raw, dict):
        raise CartError("item non valido")
    return _clean_uid(raw.get("uid")), _clean_summary(raw.get("summary"))


def _meta_str(value: Any) -> str | None:
    return value[:64] if isinstance(value, str) and value else None


def _clean_session(entity_id: str, raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("status") != STATUS_ACTIVE:
        return None
    if raw.get("entity_id") not in (None, entity_id):
        return None
    raw_items = raw.get("items")
    if not isinstance(raw_items, list):
        return None
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw_item in raw_items:
        if len(items) >= MAX_CART_ITEMS:
            break
        try:
            uid, summary = _validate_item(raw_item)
        except CartError:
            continue
        key = _item_key(uid, summary)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "uid": uid,
                "summary": summary,
                "in_cart": raw_item.get("in_cart") is True,
                "updated_by": _meta_str(raw_item.get("updated_by")),
                "updated_at": _meta_str(raw_item.get("updated_at")),
            }
        )
    return {
        "entity_id": entity_id,
        "status": STATUS_ACTIVE,
        "items": items,
        "started_by": _meta_str(raw.get("started_by")),
        "started_at": _meta_str(raw.get("started_at")),
        "updated_at": _meta_str(raw.get("updated_at")),
    }


def clean_shopping_carts(data: Any) -> dict[str, dict[str, Any]]:
    """Ripulisce le sessioni carrello lette dallo Store (solo active)."""
    if not isinstance(data, dict):
        return {}
    raw = data.get("shopping_carts")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for entity_id, record in raw.items():
        if len(cleaned) >= MAX_CART_SESSIONS:
            break
        if not isinstance(entity_id, str) or not _ENTITY_RE.match(entity_id):
            continue
        session = _clean_session(entity_id, record)
        if session is not None:
            cleaned[entity_id] = session
    return cleaned


def public_session(session: dict[str, Any] | None) -> dict[str, Any] | None:
    """Copia profonda della sessione, sicura da restituire alla card."""
    return copy.deepcopy(session) if session is not None else None


def get_session(
    carts: dict[str, dict[str, Any]], entity_id: Any
) -> dict[str, Any] | None:
    """Sessione attiva per la lista, o None se non c'è."""
    return public_session(carts.get(validate_entity_id(entity_id)))


def _merge_snapshot(
    session: dict[str, Any], raw_items: Any, *, now: str
) -> bool:
    """Aggiunge alla sessione gli articoli snapshot non ancora presenti.

    Gli articoli già in sessione conservano ``in_cart``: riaprire la card
    (o aprirla in due) non deve azzerare il carrello condiviso.
    """
    if raw_items is None:
        return False
    if not isinstance(raw_items, list):
        raise CartError("items deve essere una lista")
    if len(raw_items) > MAX_CART_ITEMS:
        raise CartError("troppi articoli")
    # Valida tutto prima di mutare: un item malformato non deve lasciare
    # la sessione condivisa mezza aggiornata.
    validated = [_validate_item(raw_item) for raw_item in raw_items]
    known = {_item_key(i["uid"], i["summary"]) for i in session["items"]}
    additions: list[dict[str, Any]] = []
    for uid, summary in validated:
        key = _item_key(uid, summary)
        if key in known:
            continue
        known.add(key)
        additions.append(
            {
                "uid": uid,
                "summary": summary,
                "in_cart": False,
                "updated_by": None,
                "updated_at": None,
            }
        )
    if len(session["items"]) + len(additions) > MAX_CART_ITEMS:
        raise CartError("limite articoli carrello raggiunto")
    session["items"].extend(additions)
    if additions:
        session["updated_at"] = now
    return bool(additions)


def start_session(
    carts: dict[str, dict[str, Any]],
    payload: Any,
    *,
    user_id: str | None,
    now: str,
) -> dict[str, Any]:
    """Avvia la sessione per la lista o restituisce quella già attiva.

    ``payload``: {"entity_id", "items"?: [{"uid"?, "summary"}]} con lo
    snapshot degli articoli da comprare. Se la sessione è già attiva lo
    snapshot viene solo integrato (nuovi articoli aggiunti fuori carrello),
    mai azzerato.
    """
    if not isinstance(payload, dict):
        raise CartError("payload non valido")
    entity_id = validate_entity_id(payload.get("entity_id"))
    existing = carts.get(entity_id)
    if existing is not None:
        _merge_snapshot(existing, payload.get("items"), now=now)
        return public_session(existing)  # type: ignore[return-value]
    if len(carts) >= MAX_CART_SESSIONS:
        raise CartError("limite sessioni carrello raggiunto")
    session: dict[str, Any] = {
        "entity_id": entity_id,
        "status": STATUS_ACTIVE,
        "items": [],
        "started_by": user_id,
        "started_at": now,
        "updated_at": now,
    }
    _merge_snapshot(session, payload.get("items"), now=now)
    carts[entity_id] = session
    return public_session(session)  # type: ignore[return-value]


def _find_item(
    session: dict[str, Any], uid: str | None, summary: str
) -> dict[str, Any] | None:
    if uid:
        for item in session["items"]:
            if item["uid"] == uid:
                return item
        return None
    for item in session["items"]:
        if item["summary"] == summary:
            return item
    return None


def toggle_item(
    carts: dict[str, dict[str, Any]],
    payload: Any,
    *,
    user_id: str | None,
    now: str,
) -> dict[str, Any]:
    """Mette/toglie un articolo dal carrello della sessione attiva.

    ``payload``: {"entity_id", "summary", "uid"?, "in_cart"?}. Senza
    ``in_cart`` inverte lo stato; con ``in_cart`` esplicito è idempotente
    (doppio tocco/retry non ribalta). Un articolo non ancora in sessione
    (aggiunto alla lista a spesa iniziata) viene inserito.
    """
    if not isinstance(payload, dict):
        raise CartError("payload non valido")
    entity_id = validate_entity_id(payload.get("entity_id"))
    uid, summary = _validate_item(payload)
    in_cart = payload.get("in_cart")
    if in_cart is not None and not isinstance(in_cart, bool):
        raise CartError("in_cart deve essere booleano")
    session = carts.get(entity_id)
    if session is None:
        raise CartError("nessuna sessione carrello attiva per questa lista")
    item = _find_item(session, uid, summary)
    if item is None:
        if len(session["items"]) >= MAX_CART_ITEMS:
            raise CartError("limite articoli carrello raggiunto")
        item = {
            "uid": uid,
            "summary": summary,
            "in_cart": False,
            "updated_by": None,
            "updated_at": None,
        }
        session["items"].append(item)
    elif uid and item["summary"] != summary:
        # Stesso uid, nome cambiato nella lista: tieni il summary fresco,
        # serve alla card per completare/registrare l'acquisto.
        item["summary"] = summary
    item["in_cart"] = in_cart if in_cart is not None else not item["in_cart"]
    item["updated_by"] = user_id
    item["updated_at"] = now
    session["updated_at"] = now
    return public_session(session)  # type: ignore[return-value]


def finish_session(
    carts: dict[str, dict[str, Any]], entity_id: Any
) -> dict[str, Any]:
    """Chiude la sessione e restituisce gli articoli da completare.

    La sessione viene rimossa da ``carts``: chi chiama (Store, sotto lock)
    persiste subito dopo, così un secondo finish non restituisce di nuovo
    gli stessi articoli. Ritorna {"entity_id", "items": [{"uid","summary"}]}
    con i soli articoli ``in_cart``, nell'ordine della sessione.
    """
    key = validate_entity_id(entity_id)
    session = carts.pop(key, None)
    if session is None:
        raise CartError("nessuna sessione carrello attiva per questa lista")
    return {
        "entity_id": key,
        "items": [
            {"uid": item["uid"], "summary": item["summary"]}
            for item in session["items"]
            if item["in_cart"]
        ],
    }


def cancel_session(carts: dict[str, dict[str, Any]], entity_id: Any) -> bool:
    """Scarta la sessione senza completare nulla. Idempotente."""
    return carts.pop(validate_entity_id(entity_id), None) is not None
