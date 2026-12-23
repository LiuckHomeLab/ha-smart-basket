"""API interna Smart Basket per Habix Shortcuts (widget telefono).

Nessun servizio HA né comando websocket nuovo: l'oggetto viene
registrato da ``async_setup_entry`` in ``hass.data[DOMAIN]["phone_api"]``
e usato solo da altre integrazioni Habix nello stesso processo.
Lista e titolo vengono dalle opzioni dell'integrazione (chiavi
``entity``/``title``, le stesse che la pagina Habix salva per la
card): nessuna lista di default, se ``entity`` non è configurata
``async_summary`` dichiara ``available=False`` e ``async_add``
solleva ``ValueError`` con messaggio italiano.

Quantità/unità viaggiano nella ``description`` dell'articolo todo
come già fa la card: ``"×2 · kg"``. Lo storico "added" è lo stesso
Store esistente (``SmartBasketStore.async_record``), così widget e
card alimentano gli stessi suggerimenti/ricorrenti.
"""

from __future__ import annotations

import logging
import re
from typing import Any

try:  # dentro HA è un package; nei test fuori da HA si carica da file
    from .const import DOMAIN
    from .shopping_associations import normalize_name
except ImportError:  # pragma: no cover
    from const import DOMAIN  # type: ignore[no-redef]
    from shopping_associations import normalize_name  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)

MAX_NAME_LEN = 80
UNITS = ("pz", "kg", "conf.", "g", "l")
_UNIT_ALIASES = {"conf": "conf.", "pz.": "pz"}
# Stessa regola della card: "×2 · nota" -> quantità 2, resto = nota/unità.
_QTY_RE = re.compile(r"^[×x]\s*(\d{1,2})\s*(?:[·\-,]\s*)?(.*)$", re.IGNORECASE)


def parse_description(description: Any) -> tuple[int, str]:
    """(quantità, unità) da description todo; default (1, "").

    ``"×2 · kg"`` -> (2, "kg"); ``"×2 · senza lattosio"`` -> (2, "")
    (la nota non è un'unità); ``"kg"`` -> (1, "kg"); altro -> (1, "").
    """
    text = str(description or "").strip()
    match = _QTY_RE.match(text)
    if match:
        quantity = min(99, max(1, int(match.group(1))))
        rest = _UNIT_ALIASES.get(match.group(2).strip().lower(),
                                 match.group(2).strip().lower())
        return quantity, rest if rest in UNITS else ""
    unit = _UNIT_ALIASES.get(text.lower(), text.lower())
    return 1, unit if unit in UNITS else ""


def build_description(quantity: int, unit: str) -> str | None:
    """Description da salvare, o None se quantità 1 senza unità."""
    if quantity > 1 or unit:
        return f"×{quantity}" + (f" · {unit}" if unit else "")
    return None


def validate_add_input(name: Any, quantity: Any = 1,
                       unit: Any = "") -> tuple[str, int, str]:
    """Valida nome/quantità/unità. ValueError con messaggio italiano."""
    clean_name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not clean_name or not normalize_name(clean_name):
        raise ValueError("Scrivi il nome dell'articolo da aggiungere.")
    if len(clean_name) > MAX_NAME_LEN:
        raise ValueError(
            f"Nome troppo lungo: massimo {MAX_NAME_LEN} caratteri.")
    if isinstance(quantity, bool):
        raise ValueError("Quantità non valida: usa un numero da 1 a 99.")
    try:
        clean_quantity = int(str(quantity).strip())
    except (TypeError, ValueError):
        raise ValueError(
            "Quantità non valida: usa un numero da 1 a 99.") from None
    if not 1 <= clean_quantity <= 99:
        raise ValueError("Quantità non valida: usa un numero da 1 a 99.")
    clean_unit = str(unit or "").strip().lower()
    clean_unit = _UNIT_ALIASES.get(clean_unit, clean_unit)
    if clean_unit and clean_unit not in UNITS:
        raise ValueError(
            "Unità non valida: usa pz, kg, conf., g, l oppure nessuna.")
    return clean_name, clean_quantity, clean_unit


def _item_view(item: dict[str, Any]) -> dict[str, Any]:
    quantity, unit = parse_description(item.get("description"))
    return {"name": str(item.get("summary") or "").strip(),
            "quantity": quantity, "unit": unit}


def recent_items(items: list[dict[str, Any]],
                 history: dict[str, Any], limit: int = 3) -> list[dict]:
    """Ultimi aggiunti ancora in lista, poi i primi da prendere.

    Ordine: ultima aggiunta osservata (history "added") più recente
    prima, solo articoli ancora ``needs_action`` (quantità/unità
    dalla loro description); se sono meno di ``limit`` si completa
    con i primi articoli da prendere non già inclusi.
    """
    active = [item for item in items
              if item.get("status") != "completed"
              and str(item.get("summary") or "").strip()]
    by_key = {normalize_name(item["summary"]): item for item in active}
    added_at = []
    for position, (key, record) in enumerate((history or {}).items()):
        if not isinstance(record, dict):
            continue
        added = record.get("added") or []
        if added and key in by_key:
            # A parità di secondo vince chi è entrato dopo nello storico.
            added_at.append((str(added[-1]), position, key))
    out: list[dict] = []
    seen: set[str] = set()
    for _, _, key in sorted(added_at, reverse=True):
        if key in seen:
            continue
        seen.add(key)
        out.append(_item_view(by_key[key]))
        if len(out) >= limit:
            return out
    for item in active:
        key = normalize_name(item["summary"])
        if key in seen:
            continue
        seen.add(key)
        out.append(_item_view(item))
        if len(out) >= limit:
            break
    return out


def build_suggestions(query: Any, history: dict[str, Any],
                      associations: dict[str, Any],
                      items: list[dict[str, Any]],
                      limit: int = 8) -> list[dict[str, Any]]:
    """Suggerimenti senza duplicati: storico, associazioni, lista.

    Filtro ``contains`` sul nome normalizzato (query vuota = i più
    utili). Storico ordinato per frequenza (acquisti+aggiunte) e
    poi recenza; categoria dall'associazione se esiste, else None.
    """
    needle = normalize_name(query)
    associations = associations or {}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def offer(name: Any, source: str) -> bool:
        clean = str(name or "").strip()
        key = normalize_name(clean)
        if not key or key in seen or (needle and needle not in key):
            return False
        seen.add(key)
        assoc = associations.get(key)
        category = assoc.get("category") if isinstance(assoc, dict) else None
        out.append({"name": clean, "category": category or None,
                    "source": source})
        return len(out) >= limit

    ranked = []
    for position, (key, record) in enumerate((history or {}).items()):
        if not isinstance(record, dict):
            continue
        purchases = record.get("purchases") or []
        added = record.get("added") or []
        frequency = len(purchases) + len(added)
        if not frequency:
            continue
        last = max([str(v) for v in purchases + added], default="")
        ranked.append((frequency, last, position,
                       str(record.get("name") or key)))
    for _, _, _, name in sorted(ranked, reverse=True):
        if offer(name, "history"):
            return out
    for record in associations.values():
        if isinstance(record, dict) and offer(record.get("name"),
                                              "association"):
            return out
    for item in items or []:
        if offer(item.get("summary"), "list"):
            return out
    return out


class SmartBasketPhoneApi:
    """Riassunto, suggerimenti e aggiunta rapida per il widget."""

    def __init__(self, hass: Any, store: Any) -> None:
        self._hass = hass
        self._store = store

    def _options(self) -> dict[str, Any]:
        entries = self._hass.config_entries.async_entries(DOMAIN)
        return dict(entries[0].options or {}) if entries else {}

    def _entity_title(self) -> tuple[str | None, str | None]:
        options = self._options()
        entity_id = str(options.get("entity") or "").strip() or None
        title = str(options.get("title") or "").strip() or None
        return entity_id, title

    async def _async_items(self, entity_id: str) -> list[dict[str, Any]]:
        response = await self._hass.services.async_call(
            "todo", "get_items",
            {"status": ["needs_action", "completed"]},
            target={"entity_id": entity_id},
            blocking=True, return_response=True)
        items = ((response or {}).get(entity_id) or {}).get("items") or []
        return [item for item in items if isinstance(item, dict)]

    async def async_summary(self) -> dict[str, Any]:
        """{available, entity_id, title, count, recent[3]} per il widget."""
        entity_id, title = self._entity_title()
        summary: dict[str, Any] = {
            "available": False, "entity_id": entity_id, "title": title,
            "count": 0, "recent": [],
        }
        if not entity_id:
            return summary
        try:
            items = await self._async_items(entity_id)
        except Exception:  # noqa: BLE001 - lista non raggiungibile: dichiarato
            _LOGGER.warning(
                "Smart Basket phone_api: lista %s non raggiungibile",
                entity_id, exc_info=True)
            return summary
        data = await self._store.async_load()
        return self._build_summary(entity_id, title, items,
                                   data.get("history") or {})

    @staticmethod
    def _build_summary(entity_id, title, items, history):
        return {
            "available": True, "entity_id": entity_id, "title": title,
            "count": sum(1 for item in items
                         if item.get("status") != "completed"),
            "recent": recent_items(items, history),
        }

    async def async_suggestions(self, query: Any = "") -> list[dict[str, Any]]:
        """[{name, category, source}] max 8, senza duplicati.

        Senza lista configurata/raggiungibile restano storico e
        associazioni: i suggerimenti non fingono articoli in lista.
        """
        entity_id, _ = self._entity_title()
        items: list[dict[str, Any]] = []
        if entity_id:
            try:
                items = await self._async_items(entity_id)
            except Exception:  # noqa: BLE001 - degrada a storico/associazioni
                _LOGGER.warning(
                    "Smart Basket phone_api: suggerimenti senza lista %s",
                    entity_id, exc_info=True)
        data = await self._store.async_load()
        return build_suggestions(query, data.get("history") or {},
                                 data.get("associations") or {}, items)

    async def async_add(self, name: Any, quantity: Any = 1,
                        unit: Any = "",
                        user_id: str | None = None) -> dict[str, Any]:
        """Aggiunge (o riattiva) un articolo; ritorna il riassunto.

        Già in lista da prendere: nessun duplicato, riassunto con
        ``already_present=True``. Completato: riattivato con
        ``update_item``. ``user_id`` è accettato per il chiamante
        (widget/utente) ma lo storico esistente non lo registra.
        """
        clean_name, clean_quantity, clean_unit = validate_add_input(
            name, quantity, unit)
        entity_id, title = self._entity_title()
        if not entity_id:
            raise ValueError(
                "Lista della spesa non configurata in Smart Basket: "
                "imposta la lista todo nelle opzioni dell'integrazione.")
        try:
            items = await self._async_items(entity_id)
        except Exception as err:  # noqa: BLE001
            raise ValueError(
                "Lista della spesa non raggiungibile: riprova tra poco."
            ) from err
        key = normalize_name(clean_name)
        existing = next(
            (item for item in items
             if normalize_name(item.get("summary")) == key), None)
        if existing is not None and existing.get("status") != "completed":
            data = await self._store.async_load()
            summary = self._build_summary(
                entity_id, title, items, data.get("history") or {})
            summary["already_present"] = True
            return summary
        description = build_description(clean_quantity, clean_unit)
        try:
            if existing is not None:
                payload: dict[str, Any] = {
                    "entity_id": entity_id,
                    "item": existing.get("uid") or existing.get("summary"),
                    "status": "needs_action",
                }
                if description is not None:
                    payload["description"] = description
                await self._hass.services.async_call(
                    "todo", "update_item", payload, blocking=True)
            else:
                payload = {"entity_id": entity_id, "item": clean_name}
                if description is not None:
                    payload["description"] = description
                await self._hass.services.async_call(
                    "todo", "add_item", payload, blocking=True)
        except Exception as err:  # noqa: BLE001
            raise ValueError(
                "Aggiunta alla lista non riuscita: riprova tra poco."
            ) from err
        try:
            await self._store.async_record(
                {"name": clean_name, "event": "added"})
        except Exception:  # noqa: BLE001 - articolo aggiunto: storico best effort
            _LOGGER.warning(
                "Smart Basket phone_api: storico 'added' non registrato "
                "per %s", clean_name, exc_info=True)
        summary = await self.async_summary()
        summary["already_present"] = False
        return summary
