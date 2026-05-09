"""Device triggers for Relay Door and Gate.

Declares all fired events as selectable triggers in the HA automation UI.
Each TRIGGER_TYPE maps to one event payload variant so the UI can offer
distinct, clearly labelled trigger options per device.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import event as event_trigger
from homeassistant.const import (
    CONF_DEVICE_ID,
    CONF_DOMAIN,
    CONF_PLATFORM,
    CONF_TYPE,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    EVENT_RDG_ALERT,
    EVENT_RDG_OPERATED,
)

# ---------------------------------------------------------------------------
# Trigger type identifiers — these become the selectable options in the UI
# ---------------------------------------------------------------------------
TRIGGER_DOOR_OPENED        = "door_opened"
TRIGGER_DOOR_CLOSED        = "door_closed"
TRIGGER_TIMEOUT_OPEN       = "timeout_open"
TRIGGER_TIMEOUT_CLOSE      = "timeout_close"
TRIGGER_FAST_CLOSE         = "fast_close"
TRIGGER_SLOWDOWN_OPEN      = "slowdown_open"
TRIGGER_SLOWDOWN_CLOSE     = "slowdown_close"

TRIGGER_TYPES = {
    TRIGGER_DOOR_OPENED,
    TRIGGER_DOOR_CLOSED,
    TRIGGER_TIMEOUT_OPEN,
    TRIGGER_TIMEOUT_CLOSE,
    TRIGGER_FAST_CLOSE,
    TRIGGER_SLOWDOWN_OPEN,
    TRIGGER_SLOWDOWN_CLOSE,
}

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES)}
)

# Map each trigger type to the event it listens on and the alert_type / direction
# payload value that narrows it.  None means "any value" (unused for operated events
# where direction is the discriminator).
_TRIGGER_MAP: dict[str, dict[str, Any]] = {
    TRIGGER_DOOR_OPENED: {
        "event_type": EVENT_RDG_OPERATED,
        "filter_key": "direction",
        "filter_value": "open",
    },
    TRIGGER_DOOR_CLOSED: {
        "event_type": EVENT_RDG_OPERATED,
        "filter_key": "direction",
        "filter_value": "close",
    },
    TRIGGER_TIMEOUT_OPEN: {
        "event_type": EVENT_RDG_ALERT,
        "filter_key": "alert_type",
        "filter_value": "timeout_open",
    },
    TRIGGER_TIMEOUT_CLOSE: {
        "event_type": EVENT_RDG_ALERT,
        "filter_key": "alert_type",
        "filter_value": "timeout_close",
    },
    TRIGGER_FAST_CLOSE: {
        "event_type": EVENT_RDG_ALERT,
        "filter_key": "alert_type",
        "filter_value": "fast_close",
    },
    TRIGGER_SLOWDOWN_OPEN: {
        "event_type": EVENT_RDG_ALERT,
        "filter_key": "alert_type",
        "filter_value": "slowdown_open",
    },
    TRIGGER_SLOWDOWN_CLOSE: {
        "event_type": EVENT_RDG_ALERT,
        "filter_key": "alert_type",
        "filter_value": "slowdown_close",
    },
}


async def async_get_triggers(
    hass: HomeAssistant, device_id: str
) -> list[dict[str, Any]]:
    """Return the list of trigger descriptors for this device.

    HA calls this to populate the trigger picker in the automation editor.
    One entry per TRIGGER_TYPE — each becomes a selectable option.
    """
    registry = er.async_get(hass)
    triggers = []

    # Confirm at least one entity for this device belongs to our domain
    entities = er.async_entries_for_device(registry, device_id)
    if not any(e.domain == DOMAIN for e in entities):
        return triggers

    for trigger_type in TRIGGER_TYPES:
        triggers.append(
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: device_id,
                CONF_TYPE: trigger_type,
            }
        )

    return triggers


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach the trigger — subscribe to the relevant HA bus event.

    HA calls this when an automation using one of our triggers is loaded.
    We delegate to the built-in event trigger platform, narrowing by
    entity_id and the payload key that identifies this specific trigger type.
    """
    trigger_type = config[CONF_TYPE]
    device_id = config[CONF_DEVICE_ID]
    mapping = _TRIGGER_MAP[trigger_type]

    # Resolve device_id → entity_id so we can filter per-entity
    registry = er.async_get(hass)
    entities = er.async_entries_for_device(registry, device_id)
    entity_ids = [e.entity_id for e in entities if e.domain == DOMAIN]

    # Build the event trigger config that the built-in platform understands
    event_config = event_trigger.TRIGGER_SCHEMA(
        {
            CONF_PLATFORM: "event",
            event_trigger.CONF_EVENT_TYPE: mapping["event_type"],
            event_trigger.CONF_EVENT_DATA: {
                "entity_id": entity_ids[0] if entity_ids else None,
                mapping["filter_key"]: mapping["filter_value"],
            },
        }
    )

    return await event_trigger.async_attach_trigger(
        hass,
        event_config,
        action,
        trigger_info,
        platform_type="device",
    )
