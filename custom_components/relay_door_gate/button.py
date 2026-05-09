"""Relay Door and Gate — diagnostic button platform.

Provides a single button that resets the slowdown learning statistics
(weekly bucket history) for both open and close directions.

The button is EntityCategory.DIAGNOSTIC and disabled by default so it
does not appear in the main entity list unless the user explicitly enables it.
"""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BTN_RESET_SLOWDOWN, COORDINATOR_KEY, DOMAIN
from .cover import device_info_for_entry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the reset slowdown button and register it with the coordinator."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id][COORDINATOR_KEY]

    entity = RDGResetSlowdownButton(
        entry_id=config_entry.entry_id,
        cover_name=config_entry.title,
        coordinator=coordinator,
    )
    async_add_entities([entity])


class RDGResetSlowdownButton(ButtonEntity):
    """Button that clears slowdown detection history on press."""

    _attr_has_entity_name = True
    _attr_name = "Reset slowdown learning"
    _attr_icon = "mdi:chart-timeline-variant-shimmer"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False  # hidden until user enables it

    def __init__(self, entry_id: str, cover_name: str, coordinator) -> None:
        self._entry_id = entry_id
        self._cover_name = cover_name
        self._coordinator = coordinator
        self._attr_unique_id = f"{entry_id}_{BTN_RESET_SLOWDOWN}"

    @property
    def device_info(self):
        return device_info_for_entry(self._entry_id, self._cover_name)

    async def async_press(self) -> None:
        """Reset the slowdown bucket history via the coordinator."""
        _LOGGER.info(
            "Slowdown reset button pressed for %s", self._cover_name
        )
        self._coordinator.reset_slowdown_stats()
