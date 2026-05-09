"""Relay Door and Gate — diagnostic timing sensors.

Four sensors exposing raw and learned timing values.
All are disabled by default (diagnostic category, entity_registry_enabled_default=False).
The user enables them to get history graphs and use them in numeric automations.

Values are pushed by the coordinator after each completed cycle — no polling.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    COORDINATOR_KEY,
    DIAG_LAST_CLOSE_DURATION,
    DIAG_LAST_OPEN_DURATION,
    DIAG_MEAN_CLOSE,
    DIAG_MEAN_OPEN,
    DOMAIN,
)
from .cover import device_info_for_entry

_LOGGER = logging.getLogger(__name__)

# (diag_key, name, icon)
_DIAG_DESCRIPTORS: list[tuple[str, str, str]] = [
    (
        DIAG_LAST_OPEN_DURATION,
        "Last open duration",
        "mdi:timer-outline",
    ),
    (
        DIAG_LAST_CLOSE_DURATION,
        "Last close duration",
        "mdi:timer-outline",
    ),
    (
        DIAG_MEAN_OPEN,
        "Learned open average",
        "mdi:chart-timeline-variant",
    ),
    (
        DIAG_MEAN_CLOSE,
        "Learned close average",
        "mdi:chart-timeline-variant",
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up diagnostic sensors and register them with the coordinator."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id][COORDINATOR_KEY]

    entities = []
    for diag_key, name, icon in _DIAG_DESCRIPTORS:
        entity = RDGDiagSensor(
            entry_id=config_entry.entry_id,
            cover_name=config_entry.title,
            diag_key=diag_key,
            name=name,
            icon=icon,
        )
        coordinator.register_diagnostic_sensor(diag_key, entity)
        entities.append(entity)

    async_add_entities(entities)


class RDGDiagSensor(SensorEntity, RestoreEntity):
    """A diagnostic sensor holding one timing value, disabled by default."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False   # disabled until user opts in
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        entry_id: str,
        cover_name: str,
        diag_key: str,
        name: str,
        icon: str,
    ) -> None:
        self._entry_id = entry_id
        self._cover_name = cover_name
        self._diag_key = diag_key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry_id}_{diag_key}"
        self._value: float | None = None

    @property
    def device_info(self):
        return device_info_for_entry(self._entry_id, self._cover_name)

    @property
    def native_value(self) -> float | None:
        return self._value

    def update_value(self, value: float) -> None:
        """Called by the coordinator after each completed cycle."""
        self._value = value
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Restore last known value across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state not in ("unknown", "unavailable"):
            try:
                self._value = float(last.state)
                _LOGGER.debug("Restored %s = %s", self._attr_name, self._value)
            except ValueError:
                pass
