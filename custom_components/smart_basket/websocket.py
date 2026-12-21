"""Comandi websocket Smart Basket: associazioni, storico, barcode, fedeltà.

Sicurezza: il websocket HA è già autenticato; qui si aggiunge validazione
stretta del payload, tetti ai record e controllo che l'integrazione sia
configurata. Possono leggere/scrivere gli utenti autenticati dell'istanza
(la lista spesa è condivisa in casa). Nessun dato personale di default:
lo Store parte vuoto. I timestamp dello storico li mette il server.

Comandi (prefisso ``smart_basket/``):
- shopping_associations/get|set|delete
- shopping_history/get|record
- shopping_barcode/set|delete
- loyalty_cards/get|set|delete (``card_id``, mai ``id``: riservato da HA)
- settings/get (opzioni integrazione per la card, impostate da Habix)
- shopping_cart/get|start|toggle|finish|cancel (sessione carrello condivisa
  per entity_id todo.*; finish chiude la sessione e restituisce gli
  articoli nel carrello da completare nella lista, cancel la scarta)

Compatibilità transitoria: gli stessi comandi sono registrati anche col
vecchio prefisso ``jarvis_cards/`` e puntano allo Store Smart Basket, così
una dashboard con la vecchia card continua a scrivere nei dati nuovi finché
Jarvis Cards non rimuove la sua copia shopping. Se Jarvis Cards viene
ricaricata dopo Smart Basket può ri-registrare i suoi handler: in quel caso
passare la dashboard a ``custom:smart-basket-card`` e ricaricare la pagina.
Eccezione: ``shopping_cart/*`` è nuovo, esiste solo col prefisso
``smart_basket/`` (la vecchia card non lo conosce).

Carte fedeltà: le "personal" le vede/modifica/elimina SOLO il proprietario,
nemmeno un amministratore tramite questi comandi; le "family" le vedono gli
utenti autenticati, le elimina il creatore o un admin. Permessi lato server.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .loyalty_cards import delete_card, upsert_card, visible_cards
from .migration import clean_data, has_data, merge_legacy
from .shopping_associations import AssociationError, normalize_name, upsert
from .shopping_cart import (
    CartError,
    cancel_session,
    finish_session,
    get_session,
    start_session,
    toggle_item,
    validate_entity_id,
)
from .shopping_history import normalize_barcode, record_event, set_barcode

_LOGGER = logging.getLogger(__name__)
STORAGE_KEY = "smart_basket.data"
LEGACY_STORAGE_KEY = "jarvis_cards.shopping_associations"
STORAGE_VERSION = 1
COMMAND_PREFIXES = ("smart_basket", "jarvis_cards")  # secondo = alias legacy


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SmartBasketStore:
    """Store HA con caricamento pigro, lock e migrazione legacy una tantum.

    Dati: {"associations", "history", "barcodes", "loyalty_cards",
    "shopping_carts", "_meta"}.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] | None = None
        self._lock = asyncio.Lock()
        self.migration_report: dict[str, int] | None = None

    async def _loaded_locked(self) -> dict[str, Any]:
        if self._data is None:
            raw = await self._store.async_load()
            data: dict[str, Any] = clean_data(raw)
            meta = raw.get("_meta") if isinstance(raw, dict) else None
            data["_meta"] = meta if isinstance(meta, dict) else {}
            if not data["_meta"].get("migrated_from_jarvis_cards"):
                legacy_raw = await Store(
                    self._hass, STORAGE_VERSION, LEGACY_STORAGE_KEY
                ).async_load()
                legacy = clean_data(legacy_raw)
                if has_data(legacy):
                    merged, imported = merge_legacy(data, legacy)
                    data.update(merged)
                    data["_meta"] = {
                        **data["_meta"],
                        "migrated_from_jarvis_cards": True,
                        "migrated_at": _now(),
                    }
                    self.migration_report = imported
                    await self._store.async_save(data)
                    _LOGGER.info(
                        "Smart Basket: migrati da Jarvis Cards %s record "
                        "(Store legacy lasciato intatto)",
                        sum(imported.values()),
                    )
            self._data = data
        return self._data

    async def async_load(self) -> dict[str, Any]:
        async with self._lock:
            return await self._loaded_locked()

    async def _save_locked(self) -> None:
        assert self._data is not None
        await self._store.async_save(self._data)

    async def async_set_association(self, payload: Any, user_id: str | None) -> dict:
        async with self._lock:
            data = await self._loaded_locked()
            record = upsert(
                data["associations"], payload, updated_by=user_id, updated_at=_now()
            )
            await self._save_locked()
            return record

    async def async_delete_association(self, name: Any) -> bool:
        key = normalize_name(name)
        if not key:
            raise AssociationError("name richiesto")
        async with self._lock:
            data = await self._loaded_locked()
            if key not in data["associations"]:
                return False
            del data["associations"][key]
            await self._save_locked()
            return True

    async def async_record(self, payload: Any) -> dict:
        async with self._lock:
            data = await self._loaded_locked()
            record = record_event(data["history"], payload, occurred_at=_now())
            await self._save_locked()
            return record

    async def async_set_barcode(
        self, payload: Any, user_id: str | None
    ) -> tuple[str, dict]:
        async with self._lock:
            data = await self._loaded_locked()
            code, record = set_barcode(
                data["barcodes"], payload, updated_by=user_id, updated_at=_now()
            )
            await self._save_locked()
            return code, record

    async def async_delete_barcode(self, code: Any) -> bool:
        normalized = normalize_barcode(code)
        if not normalized:
            raise AssociationError("code non valido")
        async with self._lock:
            data = await self._loaded_locked()
            if normalized not in data["barcodes"]:
                return False
            del data["barcodes"][normalized]
            await self._save_locked()
            return True

    async def async_loyalty_cards(self, user_id: str | None) -> list[dict]:
        async with self._lock:
            data = await self._loaded_locked()
            return visible_cards(data["loyalty_cards"], user_id)

    async def async_set_loyalty_card(
        self, payload: Any, user_id: str | None, is_admin: bool
    ) -> dict:
        async with self._lock:
            data = await self._loaded_locked()
            record = upsert_card(
                data["loyalty_cards"],
                payload,
                user_id=user_id,
                is_admin=is_admin,
                updated_at=_now(),
            )
            await self._save_locked()
            return record

    async def async_delete_loyalty_card(
        self, card_id: Any, user_id: str | None, is_admin: bool
    ) -> bool:
        async with self._lock:
            data = await self._loaded_locked()
            deleted = delete_card(
                data["loyalty_cards"], card_id, user_id=user_id, is_admin=is_admin
            )
            if deleted:
                await self._save_locked()
            return deleted

    async def async_cart_get(self, entity_id: Any) -> dict | None:
        async with self._lock:
            data = await self._loaded_locked()
            return get_session(data["shopping_carts"], entity_id)

    async def async_cart_start(self, payload: Any, user_id: str | None) -> dict:
        async with self._lock:
            data = await self._loaded_locked()
            session = start_session(
                data["shopping_carts"], payload, user_id=user_id, now=_now()
            )
            await self._save_locked()
            return session

    async def async_cart_toggle(self, payload: Any, user_id: str | None) -> dict:
        async with self._lock:
            data = await self._loaded_locked()
            session = toggle_item(
                data["shopping_carts"], payload, user_id=user_id, now=_now()
            )
            await self._save_locked()
            return session

    async def async_cart_finish(self, entity_id: Any) -> dict:
        """Chiude la sessione e restituisce gli articoli da completare.

        Atomico lato Store: rimozione e salvataggio avvengono sotto lo
        stesso lock e gli articoli vengono restituiti solo dopo il
        salvataggio; se il salvataggio fallisce la sessione viene
        ripristinata, così gli articoli non si perdono né vengono
        restituiti due volte da due finish concorrenti.
        """
        async with self._lock:
            data = await self._loaded_locked()
            carts = data["shopping_carts"]
            key = validate_entity_id(entity_id)
            original = carts.get(key)
            result = finish_session(carts, key)
            try:
                await self._save_locked()
            except Exception:
                if original is not None:
                    carts[key] = original
                raise
            return result

    async def async_cart_cancel(self, entity_id: Any) -> bool:
        async with self._lock:
            data = await self._loaded_locked()
            carts = data["shopping_carts"]
            key = validate_entity_id(entity_id)
            original = carts.get(key)
            cancelled = cancel_session(carts, key)
            if cancelled:
                try:
                    await self._save_locked()
                except Exception:
                    if original is not None:
                        carts[key] = original
                    raise
            return cancelled


def get_store(hass: HomeAssistant) -> SmartBasketStore:
    data = hass.data.setdefault(DOMAIN, {})
    store = data.get("store")
    if store is None:
        store = SmartBasketStore(hass)
        data["store"] = store
    return store


def _configured(hass: HomeAssistant) -> bool:
    return bool(hass.config_entries.async_entries(DOMAIN))


async def _guard(hass, connection, msg) -> bool:
    if _configured(hass):
        return True
    connection.send_error(msg["id"], "not_configured", "Smart Basket non configurata")
    return False


async def _assoc_get(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    data = await get_store(hass).async_load()
    connection.send_result(msg["id"], {"associations": data["associations"]})


async def _assoc_set(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user_id = connection.user.id if connection.user else None
    try:
        record = await get_store(hass).async_set_association(msg, user_id)
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_association", str(err))
        return
    connection.send_result(msg["id"], {"association": record})


async def _assoc_delete(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    try:
        deleted = await get_store(hass).async_delete_association(msg.get("name"))
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_association", str(err))
        return
    connection.send_result(msg["id"], {"deleted": deleted})


async def _history_get(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    data = await get_store(hass).async_load()
    connection.send_result(
        msg["id"], {"history": data["history"], "barcodes": data["barcodes"]}
    )


async def _history_record(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    try:
        record = await get_store(hass).async_record(msg)
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_history", str(err))
        return
    connection.send_result(msg["id"], {"product": record})


async def _barcode_set(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user_id = connection.user.id if connection.user else None
    try:
        code, record = await get_store(hass).async_set_barcode(msg, user_id)
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_barcode", str(err))
        return
    connection.send_result(msg["id"], {"code": code, "barcode": record})


async def _barcode_delete(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    try:
        deleted = await get_store(hass).async_delete_barcode(msg.get("code"))
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_barcode", str(err))
        return
    connection.send_result(msg["id"], {"deleted": deleted})


async def _loyalty_get(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user_id = connection.user.id if connection.user else None
    cards = await get_store(hass).async_loyalty_cards(user_id)
    connection.send_result(msg["id"], {"cards": cards})


async def _loyalty_set(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user = connection.user
    try:
        # "id" è riservato da HA per l'id numerico della richiesta websocket:
        # l'id carta viaggia come "card_id" e viene rimappato qui.
        payload = {k: v for k, v in msg.items() if k not in ("id", "type")}
        payload["id"] = payload.pop("card_id", None)
        record = await get_store(hass).async_set_loyalty_card(
            payload, user.id if user else None, bool(user and user.is_admin)
        )
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_loyalty_card", str(err))
        return
    connection.send_result(msg["id"], {"card": record})


async def _loyalty_delete(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user = connection.user
    try:
        deleted = await get_store(hass).async_delete_loyalty_card(
            msg.get("card_id"), user.id if user else None, bool(user and user.is_admin)
        )
    except AssociationError as err:
        connection.send_error(msg["id"], "invalid_loyalty_card", str(err))
        return
    connection.send_result(msg["id"], {"deleted": deleted})


async def _cart_get(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    try:
        cart = await get_store(hass).async_cart_get(msg.get("entity_id"))
    except CartError as err:
        connection.send_error(msg["id"], "invalid_shopping_cart", str(err))
        return
    connection.send_result(msg["id"], {"cart": cart})


async def _cart_start(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user_id = connection.user.id if connection.user else None
    try:
        cart = await get_store(hass).async_cart_start(msg, user_id)
    except CartError as err:
        connection.send_error(msg["id"], "invalid_shopping_cart", str(err))
        return
    connection.send_result(msg["id"], {"cart": cart})


async def _cart_toggle(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    user_id = connection.user.id if connection.user else None
    try:
        cart = await get_store(hass).async_cart_toggle(msg, user_id)
    except CartError as err:
        connection.send_error(msg["id"], "invalid_shopping_cart", str(err))
        return
    connection.send_result(msg["id"], {"cart": cart})


async def _cart_finish(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    try:
        result = await get_store(hass).async_cart_finish(msg.get("entity_id"))
    except CartError as err:
        connection.send_error(msg["id"], "invalid_shopping_cart", str(err))
        return
    connection.send_result(
        msg["id"],
        {"entity_id": result["entity_id"], "items": result["items"], "cart": None},
    )


async def _cart_cancel(hass, connection, msg) -> None:
    if not await _guard(hass, connection, msg):
        return
    try:
        cancelled = await get_store(hass).async_cart_cancel(msg.get("entity_id"))
    except CartError as err:
        connection.send_error(msg["id"], "invalid_shopping_cart", str(err))
        return
    connection.send_result(msg["id"], {"cancelled": cancelled, "cart": None})


_COMMANDS = (
    ("shopping_associations/get", {}, _assoc_get),
    (
        "shopping_associations/set",
        {
            vol.Required("name"): str,
            vol.Required("icon"): str,
            vol.Required("category"): str,
            vol.Optional("color"): vol.Any(str, None),
            vol.Optional("catalog_name"): vol.Any(str, None),
        },
        _assoc_set,
    ),
    ("shopping_associations/delete", {vol.Required("name"): str}, _assoc_delete),
    ("shopping_history/get", {}, _history_get),
    (
        "shopping_history/record",
        {
            vol.Required("name"): str,
            vol.Optional("event", default="purchased"): vol.In(["purchased", "added"]),
        },
        _history_record,
    ),
    (
        "shopping_barcode/set",
        {vol.Required("code"): str, vol.Required("name"): str},
        _barcode_set,
    ),
    ("shopping_barcode/delete", {vol.Required("code"): str}, _barcode_delete),
    ("loyalty_cards/get", {}, _loyalty_get),
    (
        "loyalty_cards/set",
        {
            vol.Required("store"): str,
            vol.Required("code"): str,
            vol.Optional("card_id"): vol.Any(str, None),
            vol.Optional("visibility"): vol.In(["family", "personal"]),
            vol.Optional("format"): str,
            vol.Optional("icon"): vol.Any(str, None),
            vol.Optional("color"): vol.Any(str, None),
        },
        _loyalty_set,
    ),
    ("loyalty_cards/delete", {vol.Required("card_id"): str}, _loyalty_delete),
)

# Carrello: solo prefisso smart_basket, nessun alias legacy jarvis_cards.
_CART_ITEM_SCHEMA = vol.Schema(
    {
        vol.Required("summary"): str,
        vol.Optional("uid"): vol.Any(str, None),
    },
    extra=vol.ALLOW_EXTRA,  # la card può passare l'item todo così com'è
)
SETTINGS_KEYS = (
    "entity", "title", "show_completed", "show_recurring", "show_forecast",
    "recurring_limit", "show_barcode", "barcode_lookup", "show_loyalty",
    "notify_service", "notify_services", "notify_url",
)


async def _settings_get(hass, connection, msg):
    """Opzioni della card salvate nell'integrazione (pagina Habix).

    Solo chiavi di configurazione, nessun dato personale: la card le
    applica sopra la configurazione di plancia, che resta il fallback
    finché da Habix non si salva nulla.
    """
    entries = hass.config_entries.async_entries(DOMAIN)
    options = dict(entries[0].options) if entries else {}
    connection.send_result(msg["id"], {
        "settings": {k: options[k] for k in SETTINGS_KEYS if k in options},
    })


_CART_COMMANDS = (
    ("shopping_cart/get", {vol.Required("entity_id"): str}, _cart_get),
    (
        "shopping_cart/start",
        {
            vol.Required("entity_id"): str,
            vol.Optional("items"): [_CART_ITEM_SCHEMA],
        },
        _cart_start,
    ),
    (
        "shopping_cart/toggle",
        {
            vol.Required("entity_id"): str,
            vol.Required("summary"): str,
            vol.Optional("uid"): vol.Any(str, None),
            vol.Optional("in_cart"): bool,
        },
        _cart_toggle,
    ),
    ("shopping_cart/finish", {vol.Required("entity_id"): str}, _cart_finish),
    ("shopping_cart/cancel", {vol.Required("entity_id"): str}, _cart_cancel),
)


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Registra i comandi smart_basket/* e gli alias legacy jarvis_cards/*."""
    data = hass.data.setdefault(DOMAIN, {})
    if data.get("websocket_registered"):
        return
    data["websocket_registered"] = True
    for suffix, schema, handler in _COMMANDS:
        for prefix in COMMAND_PREFIXES:
            command = websocket_api.websocket_command(
                {vol.Required("type"): f"{prefix}/{suffix}", **schema}
            )(websocket_api.async_response(handler))
            websocket_api.async_register_command(hass, command)
    settings_command = websocket_api.websocket_command(
        {vol.Required("type"): "smart_basket/settings/get"}
    )(websocket_api.async_response(_settings_get))
    websocket_api.async_register_command(hass, settings_command)
    for suffix, schema, handler in _CART_COMMANDS:
        command = websocket_api.websocket_command(
            {vol.Required("type"): f"smart_basket/{suffix}", **schema}
        )(websocket_api.async_response(handler))
        websocket_api.async_register_command(hass, command)
    _LOGGER.debug("Comandi websocket Smart Basket registrati (con alias legacy)")
