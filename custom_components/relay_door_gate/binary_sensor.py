"""Relay Door and Gate — fault binary sensors.

Seven sensors, each representing a distinct fault condition.
All are registered with the coordinator (cover entity) on setup.
State is controlled entirely by the coordinator — these sensors
do not poll; they are pushed to.

Clearing rules (sticky until next successful cycle):
  timeout_open      — clears on next successful open
  timeout_close     — clears on next successful close
  incomplete_open   — clears on next successful open   (dual sensor only)
  incomplete_close  — clears on next successful close  (dual sensor only)
  fast_close        — clears on next successful close
  slowdown_open     — clears on next successful open
  slowdown_close    — clears on next successful close
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_SENSOR_MODE,
    COORDINATOR_KEY,
    DOMAIN,
    FAULT_FAST_CLOSE,
    FAULT_INCOMPLETE_CLOSE,
    FAULT_INCOMPLETE_OPEN,
    FAULT_SLOWDOWN_CLOSE,
    FAULT_SLOWDOWN_OPEN,
    FAULT_TIMEOUT_CLOSE,
    FAULT_TIMEOUT_OPEN,
    SENSOR_MODE_DUAL,
)
from .cover import device_info_for_entry

_LOGGER = logging.getLogger(__name__)

# (fault_key, name, icon, dual_sensor_only)
_FAULT_DESCRIPTORS: list[tuple[str, str, str, bool]] = [
    (
        FAULT_TIMEOUT_OPEN,
        "Open cycle timeout",
        "mdi:timer-alert-outline",
        False,
    ),
    (
        FAULT_TIMEOUT_CLOSE,
        "Close cycle timeout",
        "mdi:timer-alert-outline",
        False,
    ),
    (
        FAULT_INCOMPLETE_OPEN,
        "Incomplete open cycle",
        "mdi:door-open",
        True,   # requires dual sensor
    ),
    (
        FAULT_INCOMPLETE_CLOSE,
        "Incomplete close cycle",
        "mdi:door-closed",
        True,   # requires dual sensor
    ),
    (
        FAULT_FAST_CLOSE,
        "Abnormal fast close",
        "mdi:alert-circle-outline",
        False,
    ),
    (
        FAULT_SLOWDOWN_OPEN,
        "Opening slowdown detected",
        "mdi:speedometer-slow",
        False,
    ),
    (
        FAULT_SLOWDOWN_CLOSE,
        "Closing slowdown detected",
        "mdi:speedometer-slow",
        False,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up all fault binary sensors and register them with the coordinator."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id][COORDINATOR_KEY]
    config = {**config_entry.data, **config_entry.options}
    sensor_mode = config.get(CONF_SENSOR_MODE, "single")
    is_dual = sensor_mode == SENSOR_MODE_DUAL

    entities = []
    for fault_key, name, icon, dual_only in _FAULT_DESCRIPTORS:
        entity = RDGFaultSensor(
            entry_id=config_entry.entry_id,
            cover_name=config_entry.title,
            fault_key=fault_key,
            name=name,
            icon=icon,
            available=not dual_only or is_dual,
        )
        coordinator.register_fault_sensor(fault_key, entity)
        entities.append(entity)

    async_add_entities(entities)


class RDGFaultSensor(BinarySensorEntity, RestoreEntity):
    """A sticky fault indicator — on until the relevant direction succeeds."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        entry_id: str,
        cover_name: str,
        fault_key: str,
        name: str,
        icon: str,
        available: bool,
    ) -> None:
        self._entry_id = entry_id
        self._cover_name = cover_name
        self._fault_key = fault_key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry_id}_{fault_key}"
        self._fault_active = False
        self._available = available

    @property
    def device_info(self):
        return device_info_for_entry(self._entry_id, self._cover_name)

    @property
    def is_on(self) -> bool:
        return self._fault_active

    @property
    def available(self) -> bool:
        # Dual-sensor-only sensors are unavailable in single-sensor mode
        return self._available

    def set_fault(self, active: bool) -> None:
        """Called by the coordinator to set or clear this fault."""
        if self._fault_active != active:
            self._fault_active = active
            _LOGGER.debug(
                "Fault sensor %s → %s", self._attr_name, "ON" if active else "OFF"
            )
            self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Restore fault state across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state == "on":
            self._fault_active = True
            _LOGGER.debug("Restored fault %s as ON", self._attr_name)
