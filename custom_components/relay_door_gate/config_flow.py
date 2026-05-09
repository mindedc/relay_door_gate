"""Config flow for Relay Door and Gate integration.

Setup step sequence
───────────────────
  user          → cover type (garage/door/gate) + name
  relay_mode    → relay mode, sensor mode, physical alarm enable
  relay_config  → (pulse mode) relay entity + pulse ms
  button_config → (button mode) trigger button entity
  single_sensor → (single mode) one sensor + polarity
  dual_sensor   → (dual mode) two sensors + polarity each
  alarm_config  → (alarm enabled only) delay + alarm relay entity
  timing        → time estimates, debounce, error pct

Reconfigure mirrors the same sequence via the options flow.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_COVER_DOMAIN,
    CONF_RELAY_MODE,
    CONF_PHYSICAL_ALARM_ENABLED,
    CONF_SENSOR_MODE,
    CONF_RELAY_ENTITY,
    CONF_RELAY_PULSE_MS,
    CONF_BUTTON_ENTITY,
    CONF_SENSOR_ENTITY,
    CONF_SENSOR_CLOSED_STATE,
    CONF_SENSOR_CLOSED_ENTITY,
    CONF_SENSOR_OPEN_ENTITY,
    CONF_SENSOR_OPEN_STATE,
    CONF_PHYSICAL_ALARM_DELAY_S,
    CONF_PHYSICAL_ALARM_ENTITY,
    CONF_INITIAL_OPEN_TIME,
    CONF_INITIAL_CLOSE_TIME,
    CONF_ERROR_PCT,
    CONF_DEBOUNCE_MS,
    COVER_DOMAIN_GARAGE,
    COVER_DOMAIN_DOOR,
    COVER_DOMAIN_GATE,
    DEFAULT_COVER_DOMAIN,
    DEFAULT_RELAY_MODE,
    DEFAULT_RELAY_PULSE_MS,
    DEFAULT_PHYSICAL_ALARM_ENABLED,
    DEFAULT_PHYSICAL_ALARM_DELAY_S,
    DEFAULT_SENSOR_MODE,
    DEFAULT_INITIAL_OPEN_TIME,
    DEFAULT_INITIAL_CLOSE_TIME,
    DEFAULT_ERROR_PCT,
    DEFAULT_DEBOUNCE_MS,
    RELAY_MODE_PULSE,
    RELAY_MODE_BUTTON,
    SENSOR_MODE_SINGLE,
    SENSOR_MODE_DUAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Step IDs — HA requires first step = "user"
STEP_USER        = "user"        # cover type + name
STEP_RELAY_MODE  = "relay_mode"  # relay mode, sensor mode, alarm toggle
STEP_RELAY_CONFIG  = "relay_config"
STEP_BUTTON_CONFIG = "button_config"
STEP_SINGLE_SENSOR = "single_sensor"
STEP_DUAL_SENSOR   = "dual_sensor"
STEP_ALARM_CONFIG  = "alarm_config"
STEP_TIMING        = "timing"


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------

def _schema_user(d: dict) -> vol.Schema:
    """Step 1 — cover type and name."""
    return vol.Schema({
        vol.Required(
            CONF_COVER_DOMAIN,
            default=d.get(CONF_COVER_DOMAIN, DEFAULT_COVER_DOMAIN),
        ): selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": COVER_DOMAIN_GARAGE, "label": "Garage Door"},
                {"value": COVER_DOMAIN_DOOR,   "label": "Door"},
                {"value": COVER_DOMAIN_GATE,   "label": "Gate"},
            ],
            mode=selector.SelectSelectorMode.LIST,
        )),
        vol.Required("name", default=d.get("name", "")): selector.TextSelector(),
    })


def _schema_relay_mode(d: dict) -> vol.Schema:
    """Step 2 — relay mode, sensor mode, alarm toggle."""
    return vol.Schema({
        vol.Required(CONF_RELAY_MODE, default=d.get(CONF_RELAY_MODE, DEFAULT_RELAY_MODE)):
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=[
                    {"value": RELAY_MODE_PULSE,  "label": "Relay pulse"},
                    {"value": RELAY_MODE_BUTTON, "label": "Button press"},
                ],
                mode=selector.SelectSelectorMode.LIST,
            )),
        vol.Required(CONF_SENSOR_MODE, default=d.get(CONF_SENSOR_MODE, DEFAULT_SENSOR_MODE)):
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=[
                    {"value": SENSOR_MODE_SINGLE, "label": "Single sensor"},
                    {"value": SENSOR_MODE_DUAL,   "label": "Dual sensor — separate open and closed"},
                ],
                mode=selector.SelectSelectorMode.LIST,
            )),
        vol.Required(
            CONF_PHYSICAL_ALARM_ENABLED,
            default=d.get(CONF_PHYSICAL_ALARM_ENABLED, DEFAULT_PHYSICAL_ALARM_ENABLED),
        ): selector.BooleanSelector(),
    })


def _schema_relay_config(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_RELAY_ENTITY, default=d.get(CONF_RELAY_ENTITY, "")):
            selector.EntitySelector(selector.EntitySelectorConfig(domain=SWITCH_DOMAIN)),
        vol.Required(
            CONF_RELAY_PULSE_MS,
            default=d.get(CONF_RELAY_PULSE_MS, DEFAULT_RELAY_PULSE_MS),
        ): selector.NumberSelector(selector.NumberSelectorConfig(
            min=50, max=10000, step=50, unit_of_measurement="ms",
            mode=selector.NumberSelectorMode.BOX,
        )),
    })


def _schema_button_config(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_BUTTON_ENTITY, default=d.get(CONF_BUTTON_ENTITY, "")):
            selector.EntitySelector(selector.EntitySelectorConfig(domain=BUTTON_DOMAIN)),
    })


def _schema_single_sensor(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_SENSOR_ENTITY, default=d.get(CONF_SENSOR_ENTITY, "")):
            selector.EntitySelector(selector.EntitySelectorConfig(domain=BINARY_SENSOR_DOMAIN)),
        vol.Required(
            CONF_SENSOR_CLOSED_STATE,
            default=d.get(CONF_SENSOR_CLOSED_STATE, "on"),
        ): selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": "on",  "label": "Sensor ON  →  door is CLOSED"},
                {"value": "off", "label": "Sensor OFF  →  door is CLOSED"},
            ],
            mode=selector.SelectSelectorMode.LIST,
        )),
    })


def _schema_dual_sensor(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_SENSOR_CLOSED_ENTITY, default=d.get(CONF_SENSOR_CLOSED_ENTITY, "")):
            selector.EntitySelector(selector.EntitySelectorConfig(domain=BINARY_SENSOR_DOMAIN)),
        vol.Required(
            CONF_SENSOR_CLOSED_STATE,
            default=d.get(CONF_SENSOR_CLOSED_STATE, "on"),
        ): selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": "on",  "label": "Closed sensor ON  →  door is CLOSED"},
                {"value": "off", "label": "Closed sensor OFF  →  door is CLOSED"},
            ],
            mode=selector.SelectSelectorMode.LIST,
        )),
        vol.Required(CONF_SENSOR_OPEN_ENTITY, default=d.get(CONF_SENSOR_OPEN_ENTITY, "")):
            selector.EntitySelector(selector.EntitySelectorConfig(domain=BINARY_SENSOR_DOMAIN)),
        vol.Required(
            CONF_SENSOR_OPEN_STATE,
            default=d.get(CONF_SENSOR_OPEN_STATE, "on"),
        ): selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": "on",  "label": "Open sensor ON  →  door is OPEN"},
                {"value": "off", "label": "Open sensor OFF  →  door is OPEN"},
            ],
            mode=selector.SelectSelectorMode.LIST,
        )),
    })


def _schema_alarm_config(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(
            CONF_PHYSICAL_ALARM_DELAY_S,
            default=d.get(CONF_PHYSICAL_ALARM_DELAY_S, DEFAULT_PHYSICAL_ALARM_DELAY_S),
        ): selector.NumberSelector(selector.NumberSelectorConfig(
            min=1, max=60, step=1, unit_of_measurement="seconds",
            mode=selector.NumberSelectorMode.BOX,
        )),
        vol.Optional(CONF_PHYSICAL_ALARM_ENTITY, default=d.get(CONF_PHYSICAL_ALARM_ENTITY, "")):
            selector.EntitySelector(selector.EntitySelectorConfig(domain=SWITCH_DOMAIN)),
    })


def _schema_timing(d: dict, include_reset: bool = False) -> vol.Schema:
    fields: dict = {
        vol.Required(
            CONF_INITIAL_OPEN_TIME,
            default=d.get(CONF_INITIAL_OPEN_TIME, DEFAULT_INITIAL_OPEN_TIME),
        ): selector.NumberSelector(selector.NumberSelectorConfig(
            min=1, max=300, step=1, unit_of_measurement="seconds",
            mode=selector.NumberSelectorMode.BOX,
        )),
        vol.Required(
            CONF_INITIAL_CLOSE_TIME,
            default=d.get(CONF_INITIAL_CLOSE_TIME, DEFAULT_INITIAL_CLOSE_TIME),
        ): selector.NumberSelector(selector.NumberSelectorConfig(
            min=1, max=300, step=1, unit_of_measurement="seconds",
            mode=selector.NumberSelectorMode.BOX,
        )),
        vol.Required(
            CONF_ERROR_PCT,
            default=d.get(CONF_ERROR_PCT, DEFAULT_ERROR_PCT),
        ): selector.NumberSelector(selector.NumberSelectorConfig(
            min=5, max=100, step=5, unit_of_measurement="%",
            mode=selector.NumberSelectorMode.BOX,
        )),
        vol.Required(
            CONF_DEBOUNCE_MS,
            default=d.get(CONF_DEBOUNCE_MS, DEFAULT_DEBOUNCE_MS),
        ): selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=10000, step=100, unit_of_measurement="ms",
            mode=selector.NumberSelectorMode.BOX,
        )),
    }
    if include_reset:
        fields[vol.Optional("reset_learned_times", default=False)] = selector.BooleanSelector()
    return vol.Schema(fields)


# ---------------------------------------------------------------------------
# Config flow
# ---------------------------------------------------------------------------

class SmartCoverConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Multi-step setup flow for Relay Door and Gate."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        """Step 1 — Cover type and name."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_relay_mode()

        return self.async_show_form(step_id=STEP_USER, data_schema=_schema_user({}))

    async def async_step_relay_mode(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        """Step 2 — Relay mode, sensor mode, alarm toggle."""
        if user_input is not None:
            self._data.update(user_input)
            if user_input[CONF_RELAY_MODE] == RELAY_MODE_PULSE:
                return await self.async_step_relay_config()
            return await self.async_step_button_config()

        return self.async_show_form(
            step_id=STEP_RELAY_MODE, data_schema=_schema_relay_mode({})
        )

    async def async_step_relay_config(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_sensor_step()

        return self.async_show_form(
            step_id=STEP_RELAY_CONFIG, data_schema=_schema_relay_config({})
        )

    async def async_step_button_config(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_sensor_step()

        return self.async_show_form(
            step_id=STEP_BUTTON_CONFIG, data_schema=_schema_button_config({})
        )

    async def _goto_sensor_step(self):
        if self._data.get(CONF_SENSOR_MODE) == SENSOR_MODE_SINGLE:
            return await self.async_step_single_sensor()
        return await self.async_step_dual_sensor()

    async def async_step_single_sensor(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_alarm_or_timing()

        return self.async_show_form(
            step_id=STEP_SINGLE_SENSOR, data_schema=_schema_single_sensor({})
        )

    async def async_step_dual_sensor(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_alarm_or_timing()

        return self.async_show_form(
            step_id=STEP_DUAL_SENSOR, data_schema=_schema_dual_sensor({})
        )

    async def _goto_alarm_or_timing(self):
        if self._data.get(CONF_PHYSICAL_ALARM_ENABLED):
            return await self.async_step_alarm_config()
        return await self.async_step_timing()

    async def async_step_alarm_config(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_timing()

        return self.async_show_form(
            step_id=STEP_ALARM_CONFIG, data_schema=_schema_alarm_config({})
        )

    async def async_step_timing(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            name = self._data.pop("name", "Relay Door and Gate")
            return self.async_create_entry(title=name, data=self._data)

        return self.async_show_form(
            step_id=STEP_TIMING, data_schema=_schema_timing({})
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SmartCoverOptionsFlow(config_entry)


# ---------------------------------------------------------------------------
# Options (reconfigure) flow
# ---------------------------------------------------------------------------

class SmartCoverOptionsFlow(config_entries.OptionsFlow):
    """Mirrors setup flow, pre-filled with current values."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry
        self._cur: dict[str, Any] = {**config_entry.data, **config_entry.options}
        self._data: dict[str, Any] = {}

    async def async_step_init(self, user_input=None):
        return await self.async_step_user()

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_relay_mode()

        return self.async_show_form(step_id=STEP_USER, data_schema=_schema_user(self._cur))

    async def async_step_relay_mode(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            if user_input[CONF_RELAY_MODE] == RELAY_MODE_PULSE:
                return await self.async_step_relay_config()
            return await self.async_step_button_config()

        return self.async_show_form(
            step_id=STEP_RELAY_MODE, data_schema=_schema_relay_mode(self._cur)
        )

    async def async_step_relay_config(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_sensor_step()

        return self.async_show_form(
            step_id=STEP_RELAY_CONFIG, data_schema=_schema_relay_config(self._cur)
        )

    async def async_step_button_config(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_sensor_step()

        return self.async_show_form(
            step_id=STEP_BUTTON_CONFIG, data_schema=_schema_button_config(self._cur)
        )

    async def _goto_sensor_step(self):
        if self._data.get(CONF_SENSOR_MODE) == SENSOR_MODE_SINGLE:
            return await self.async_step_single_sensor()
        return await self.async_step_dual_sensor()

    async def async_step_single_sensor(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_alarm_or_timing()

        return self.async_show_form(
            step_id=STEP_SINGLE_SENSOR, data_schema=_schema_single_sensor(self._cur)
        )

    async def async_step_dual_sensor(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self._goto_alarm_or_timing()

        return self.async_show_form(
            step_id=STEP_DUAL_SENSOR, data_schema=_schema_dual_sensor(self._cur)
        )

    async def _goto_alarm_or_timing(self):
        if self._data.get(CONF_PHYSICAL_ALARM_ENABLED):
            return await self.async_step_alarm_config()
        return await self.async_step_timing()

    async def async_step_alarm_config(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_timing()

        return self.async_show_form(
            step_id=STEP_ALARM_CONFIG, data_schema=_schema_alarm_config(self._cur)
        )

    async def async_step_timing(self, user_input=None):
        if user_input is not None:
            reset = user_input.pop("reset_learned_times", False)
            self._data.update(user_input)
            self._data["_reset_learned"] = reset
            return self.async_create_entry(title="", data=self._data)

        return self.async_show_form(
            step_id=STEP_TIMING,
            data_schema=_schema_timing(self._cur, include_reset=True),
        )
