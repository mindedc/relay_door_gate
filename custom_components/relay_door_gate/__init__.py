"""Relay Door and Gate integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import COORDINATOR_KEY, DOMAIN
from .cover import RDGCoverEntity

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.COVER, Platform.BINARY_SENSOR, Platform.SENSOR, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Relay Door and Gate from a config entry.

    The coordinator (cover entity) is instantiated here — before platform
    setup — so binary_sensor and sensor platforms are guaranteed to find it
    in hass.data regardless of the order HA calls their async_setup_entry.
    """
    hass.data.setdefault(DOMAIN, {})

    config = {**entry.data, **entry.options}
    reset = config.pop("_reset_learned", False)

    coordinator = RDGCoverEntity(
        hass=hass,
        entry_id=entry.entry_id,
        unique_id=entry.entry_id,
        name=entry.title,
        config=config,
        reset_learning=reset,
    )

    # Store in a plain mutable dict — entry.data is a mappingproxy (read-only)
    hass.data[DOMAIN][entry.entry_id] = {COORDINATOR_KEY: coordinator}

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
