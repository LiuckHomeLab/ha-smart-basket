"""Smart Basket: lista spesa, catalogo, ricorrenti, barcode, carte fedeltà."""

from __future__ import annotations

import logging
import os

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import CARD_URLS, DOMAIN, VERSION
from .websocket import async_register_websocket, get_store

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    async_register_websocket(hass)
    if "frontend" in hass.config.components and "http" in hass.config.components:
        try:
            from homeassistant.components.frontend import add_extra_js_url
            from homeassistant.components.http import StaticPathConfig

            frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")
            await hass.http.async_register_static_paths(
                [StaticPathConfig("/smart_basket", frontend_dir, False)]
            )
            for url in CARD_URLS:
                add_extra_js_url(hass, f"{url}?v={VERSION}")
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Registrazione card Smart Basket fallita")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = True
    # Carica subito lo Store: esegue l'eventuale migrazione una tantum da
    # Jarvis Cards al primo setup, prima che la card venga usata.
    await get_store(hass).async_load()
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return True
