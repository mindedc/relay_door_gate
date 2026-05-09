"""Relay Door and Gate — cover entity and coordinator."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.storage import Store

from .const import (
    ATTR_DOOR_STATE_DETAIL,
    ATTR_LAST_ALERT,
    ATTR_LEARNED_CLOSE_TIME,
    ATTR_LEARNED_OPEN_TIME,
    ATTR_OPERATION_ELAPSED,
    ATTR_SAMPLE_COUNT_CLOSE,
    ATTR_SAMPLE_COUNT_OPEN,
    ATTR_TIMING_CONFIDENCE,
    CONF_BUTTON_ENTITY,
    CONF_COVER_DOMAIN,
    CONF_DEBOUNCE_MS,
    CONF_ERROR_PCT,
    CONF_INITIAL_CLOSE_TIME,
    CONF_INITIAL_OPEN_TIME,
    CONF_PHYSICAL_ALARM_DELAY_S,
    CONF_PHYSICAL_ALARM_ENABLED,
    CONF_PHYSICAL_ALARM_ENTITY,
    CONF_RELAY_ENTITY,
    CONF_RELAY_MODE,
    CONF_RELAY_PULSE_MS,
    CONF_SENSOR_CLOSED_ENTITY,
    CONF_SENSOR_CLOSED_STATE,
    CONF_SENSOR_ENTITY,
    CONF_SENSOR_MODE,
    CONF_SENSOR_OPEN_ENTITY,
    CONF_SENSOR_OPEN_STATE,
    COORDINATOR_KEY,
    COVER_DOMAIN_DOOR,
    COVER_DOMAIN_GATE,
    DEFAULT_COVER_DOMAIN,
    DEFAULT_DEBOUNCE_MS,
    DEFAULT_ERROR_PCT,
    DEFAULT_INITIAL_CLOSE_TIME,
    DEFAULT_INITIAL_OPEN_TIME,
    DEFAULT_PHYSICAL_ALARM_DELAY_S,
    DEFAULT_PHYSICAL_ALARM_ENABLED,
    DEFAULT_RELAY_PULSE_MS,
    DETAIL_STATE_CLOSED,
    DETAIL_STATE_CLOSING,
    DETAIL_STATE_ERROR_CLOSE,
    DETAIL_STATE_ERROR_OPEN,
    DETAIL_STATE_OPEN,
    DETAIL_STATE_OPENING,
    DETAIL_STATE_UNKNOWN,
    DIAG_LAST_CLOSE_DURATION,
    DIAG_LAST_OPEN_DURATION,
    DIAG_MEAN_CLOSE,
    DIAG_MEAN_OPEN,
    DOMAIN,
    EVENT_RDG_ALERT,
    EVENT_RDG_OPERATED,
    FAULT_FAST_CLOSE,
    FAULT_INCOMPLETE_CLOSE,
    FAULT_INCOMPLETE_OPEN,
    FAULT_SLOWDOWN_CLOSE,
    FAULT_SLOWDOWN_OPEN,
    FAULT_TIMEOUT_CLOSE,
    FAULT_TIMEOUT_OPEN,
    FAST_CLOSE_SIGMA,
    MIN_BUCKET_SAMPLES,
    MIN_BUCKETS_FOR_TREND,
    NUM_WEEKLY_BUCKETS,
    RELAY_MODE_BUTTON,
    RELAY_MODE_PULSE,
    SENSOR_MODE_DUAL,
    SENSOR_MODE_SINGLE,
    SLOWDOWN_TREND_PCT,
)
from .timing import TimingLearner

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 4

# Map config string → CoverDeviceClass
_DEVICE_CLASS_MAP = {
    "garage": CoverDeviceClass.GARAGE,
    COVER_DOMAIN_DOOR: CoverDeviceClass.DOOR,
    COVER_DOMAIN_GATE: CoverDeviceClass.GATE,
}


async def async_setup_entry(hass, config_entry, async_add_entities):
    """HA platform entry point — retrieves the coordinator created in __init__.py."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id][COORDINATOR_KEY]
    async_add_entities([coordinator], update_before_add=False)


def device_info_for_entry(entry_id: str, name: str) -> DeviceInfo:
    """Shared DeviceInfo so all entities appear under one device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name=name,
        manufacturer="Relay Door and Gate",
        model="Heuristic Door Controller",
    )


class RDGCoverEntity(CoverEntity, RestoreEntity):
    """Cover entity that also coordinates fault and diagnostic sensors."""

    _attr_supported_features = (
        CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    )
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        unique_id: str,
        name: str,
        config: dict[str, Any],
        reset_learning: bool = False,
    ) -> None:
        self.hass = hass
        self._entry_id = entry_id
        self._name = name
        self._attr_unique_id = unique_id
        self._attr_name = name
        self._reset_learning = reset_learning

        # Cover device class from config
        cover_domain = config.get(CONF_COVER_DOMAIN, DEFAULT_COVER_DOMAIN)
        self._attr_device_class = _DEVICE_CLASS_MAP.get(cover_domain, CoverDeviceClass.GARAGE)

        # Relay / actuation
        self._relay_mode: str = config.get(CONF_RELAY_MODE, RELAY_MODE_PULSE)
        self._relay_entity: Optional[str] = config.get(CONF_RELAY_ENTITY)
        self._relay_pulse_ms: int = config.get(CONF_RELAY_PULSE_MS, DEFAULT_RELAY_PULSE_MS)
        self._button_entity: Optional[str] = config.get(CONF_BUTTON_ENTITY)

        # Sensor config
        self._sensor_mode: str = config.get(CONF_SENSOR_MODE, SENSOR_MODE_SINGLE)
        self._sensor_entity: Optional[str] = config.get(CONF_SENSOR_ENTITY)
        self._sensor_closed_state: str = config.get(CONF_SENSOR_CLOSED_STATE, "on")
        self._sensor_closed_entity: Optional[str] = config.get(CONF_SENSOR_CLOSED_ENTITY)
        self._sensor_open_entity: Optional[str] = config.get(CONF_SENSOR_OPEN_ENTITY)
        self._sensor_open_state: str = config.get(CONF_SENSOR_OPEN_STATE, "on")

        # Debounce — per sensor entity ID → last trigger monotonic timestamp
        self._debounce_ms: int = int(config.get(CONF_DEBOUNCE_MS, DEFAULT_DEBOUNCE_MS))
        self._last_trigger_ts: dict[str, float] = {}

        # Physical alarm
        self._alarm_enabled: bool = config.get(CONF_PHYSICAL_ALARM_ENABLED, DEFAULT_PHYSICAL_ALARM_ENABLED)
        self._alarm_delay_s: float = float(config.get(CONF_PHYSICAL_ALARM_DELAY_S, DEFAULT_PHYSICAL_ALARM_DELAY_S))
        self._alarm_entity: Optional[str] = config.get(CONF_PHYSICAL_ALARM_ENTITY) or None

        # Timing learner
        self._learner = TimingLearner(
            initial_open=config.get(CONF_INITIAL_OPEN_TIME, DEFAULT_INITIAL_OPEN_TIME),
            initial_close=config.get(CONF_INITIAL_CLOSE_TIME, DEFAULT_INITIAL_CLOSE_TIME),
            num_buckets=NUM_WEEKLY_BUCKETS,
            min_bucket_samples=MIN_BUCKET_SAMPLES,
            min_buckets_for_trend=MIN_BUCKETS_FOR_TREND,
            error_pct=config.get(CONF_ERROR_PCT, DEFAULT_ERROR_PCT),
            fast_close_sigma=FAST_CLOSE_SIGMA,
            slowdown_trend_pct=SLOWDOWN_TREND_PCT,
        )

        # Runtime state
        self._detail_state: str = DETAIL_STATE_UNKNOWN
        self._is_closed: Optional[bool] = None
        self._is_open: Optional[bool] = None
        self._operation_start: Optional[float] = None
        self._commanded_direction: Optional[str] = None
        self._last_alert: Optional[str] = None
        self._operation_elapsed: float = 0.0
        self._timeout_task: Optional[asyncio.Task] = None
        self._manual_start_ts: Optional[float] = None
        self._manual_start_timeout: Optional[float] = None  # Option C: threshold at start of travel

        # Child sensor registries
        self._fault_sensors: dict[str, Any] = {}
        self._diag_sensors: dict[str, Any] = {}

        self._store = Store(hass, STORE_VERSION, f"{DOMAIN}.{unique_id}")

    # ------------------------------------------------------------------
    # DeviceInfo
    # ------------------------------------------------------------------

    @property
    def device_info(self) -> DeviceInfo:
        return device_info_for_entry(self._entry_id, self._name)

    # ------------------------------------------------------------------
    # Child sensor registration
    # ------------------------------------------------------------------

    def register_fault_sensor(self, key: str, entity: Any) -> None:
        self._fault_sensors[key] = entity

    def register_diagnostic_sensor(self, key: str, entity: Any) -> None:
        self._diag_sensors[key] = entity

    def reset_slowdown_stats(self) -> None:
        """Reset only the weekly bucket data used for slowdown detection.

        Called by the diagnostic reset button. Clears the bucket history in
        both DirectionLearner instances so trend analysis starts fresh.
        The per-bucket sample threshold and all other detection parameters
        are preserved. Fault sensors for slowdown are cleared immediately.
        """
        self._learner.reset_slowdown_buckets()
        self._clear_fault(FAULT_SLOWDOWN_OPEN)
        self._clear_fault(FAULT_SLOWDOWN_CLOSE)
        self.hass.async_create_task(self._save_timing())
        _LOGGER.info("Slowdown learning statistics reset for %s", self.name)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        if not self._reset_learning:
            stored = await self._store.async_load()
            if stored:
                try:
                    self._learner = TimingLearner.from_dict(stored)
                    _LOGGER.debug("Timing restored for %s", self.name)
                except Exception as exc:  # pylint: disable=broad-except
                    _LOGGER.warning("Could not restore timing: %s", exc)
        else:
            _LOGGER.info("Learned timing reset for %s", self.name)
            await self._store.async_remove()

        self._refresh_door_state(initial=True)

        watch = []
        if self._sensor_mode == SENSOR_MODE_SINGLE and self._sensor_entity:
            watch.append(self._sensor_entity)
        else:
            if self._sensor_closed_entity:
                watch.append(self._sensor_closed_entity)
            if self._sensor_open_entity:
                watch.append(self._sensor_open_entity)

        if watch:
            self.async_on_remove(
                async_track_state_change_event(self.hass, watch, self._handle_sensor_event)
            )

    async def async_will_remove_from_hass(self) -> None:
        self._cancel_timeout()

    # ------------------------------------------------------------------
    # CoverEntity interface
    # ------------------------------------------------------------------

    @property
    def is_closed(self) -> Optional[bool]:
        return self._is_closed

    @property
    def is_opening(self) -> bool:
        return self._detail_state == DETAIL_STATE_OPENING

    @property
    def is_closing(self) -> bool:
        return self._detail_state == DETAIL_STATE_CLOSING

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            ATTR_DOOR_STATE_DETAIL: self._detail_state,
            ATTR_LEARNED_OPEN_TIME: round(self._learner.learned_open_mean, 2),
            ATTR_LEARNED_CLOSE_TIME: round(self._learner.learned_close_mean, 2),
            ATTR_SAMPLE_COUNT_OPEN: self._learner.open_sample_count,
            ATTR_SAMPLE_COUNT_CLOSE: self._learner.close_sample_count,
            ATTR_TIMING_CONFIDENCE: self._learner.timing_confidence,
            ATTR_LAST_ALERT: self._last_alert,
            ATTR_OPERATION_ELAPSED: round(self._operation_elapsed, 2),
        }

    async def async_open_cover(self, **kwargs: Any) -> None:
        if self._detail_state in (DETAIL_STATE_OPEN, DETAIL_STATE_OPENING):
            return
        self._commanded_direction = "open"
        self._detail_state = DETAIL_STATE_OPENING
        self._operation_start = time.monotonic()
        self.async_write_ha_state()
        await self._safe_trigger()
        self._schedule_timeout(self._learner.open_timeout)

    async def async_close_cover(self, **kwargs: Any) -> None:
        if self._detail_state in (DETAIL_STATE_CLOSED, DETAIL_STATE_CLOSING):
            return
        self._commanded_direction = "close"
        self._detail_state = DETAIL_STATE_CLOSING
        self._operation_start = time.monotonic()
        self.async_write_ha_state()
        await self._safe_trigger()
        self._schedule_timeout(self._learner.close_timeout)

    async def async_stop_cover(self, **kwargs: Any) -> None:
        self._cancel_timeout()
        await self._trigger_relay()
        await self._alarm_off()
        self._commanded_direction = None
        self._operation_start = None
        self._detail_state = DETAIL_STATE_UNKNOWN
        self.async_write_ha_state()

    # ------------------------------------------------------------------
    # Actuation
    # ------------------------------------------------------------------

    async def _safe_trigger(self) -> None:
        if self._alarm_enabled and self._alarm_entity:
            await self._alarm_on()
            await asyncio.sleep(self._alarm_delay_s)
        await self._trigger_relay()

    async def _trigger_relay(self) -> None:
        if self._relay_mode == RELAY_MODE_BUTTON:
            if self._button_entity:
                await self.hass.services.async_call(
                    "button", "press", {"entity_id": self._button_entity}, blocking=True
                )
        else:
            if self._relay_entity:
                await self.hass.services.async_call(
                    "switch", "turn_on", {"entity_id": self._relay_entity}, blocking=True
                )
                await asyncio.sleep(self._relay_pulse_ms / 1000.0)
                await self.hass.services.async_call(
                    "switch", "turn_off", {"entity_id": self._relay_entity}, blocking=True
                )

    async def _alarm_on(self) -> None:
        if self._alarm_entity:
            try:
                await self.hass.services.async_call(
                    "switch", "turn_on", {"entity_id": self._alarm_entity}, blocking=True
                )
            except Exception as exc:  # pylint: disable=broad-except
                _LOGGER.warning("Physical alarm ON failed: %s", exc)

    async def _alarm_off(self) -> None:
        if self._alarm_enabled and self._alarm_entity:
            try:
                await self.hass.services.async_call(
                    "switch", "turn_off", {"entity_id": self._alarm_entity}, blocking=True
                )
            except Exception as exc:  # pylint: disable=broad-except
                _LOGGER.warning("Physical alarm OFF failed: %s", exc)

    # ------------------------------------------------------------------
    # Sensor event handling with per-sensor debounce
    # ------------------------------------------------------------------

    @callback
    def _handle_sensor_event(self, event) -> None:
        """Handle sensor state changes, applying per-sensor debounce."""
        entity_id: str = event.data.get("entity_id", "")
        now = time.monotonic()

        # Per-sensor debounce — ignore retriggering within the debounce window
        if self._debounce_ms > 0:
            last = self._last_trigger_ts.get(entity_id, 0.0)
            elapsed_since_last = (now - last) * 1000.0  # convert to ms
            if elapsed_since_last < self._debounce_ms:
                _LOGGER.debug(
                    "Debouncing sensor %s (%.0fms since last trigger, window %dms)",
                    entity_id, elapsed_since_last, self._debounce_ms,
                )
                return

        self._last_trigger_ts[entity_id] = now

        prev_closed = self._is_closed
        prev_open = self._is_open
        self._refresh_door_state()

        # --- HA-commanded operation in progress ---
        if self._operation_start is not None:
            elapsed = now - self._operation_start

            if self._commanded_direction == "open" and self._is_open:
                # Reached the open limit — successful open
                self._cancel_timeout()
                self._operation_elapsed = elapsed
                self._learner.record_open(elapsed)
                self._detail_state = DETAIL_STATE_OPEN
                self._operation_start = None
                self._commanded_direction = None
                self.hass.async_create_task(self._on_open_complete(elapsed, manual=False))

            elif self._commanded_direction == "close" and self._is_closed:
                # Reached the closed limit — successful close
                self._cancel_timeout()
                self._operation_elapsed = elapsed
                self._learner.record_close(elapsed)
                self._detail_state = DETAIL_STATE_CLOSED
                self._operation_start = None
                self._commanded_direction = None
                self.hass.async_create_task(self._on_close_complete(elapsed, manual=False))

            elif self._commanded_direction == "close" and self._is_open:
                # Was closing but door returned to open limit — stopped/reversed
                # externally (RF remote, wall button, obstacle detection, etc.)
                _LOGGER.info(
                    "%s returned to open limit during close — incomplete close cycle "
                    "(external stop detected via sensor)",
                    self.name,
                )
                self._cancel_timeout()
                self._detail_state = DETAIL_STATE_OPEN
                self._operation_start = None
                self._commanded_direction = None
                self._manual_start_ts = None
                self._manual_start_timeout = None
                self._set_fault(FAULT_INCOMPLETE_CLOSE)
                self._fire_alert(
                    alert_type="incomplete_close",
                    message=(
                        f"{self.name} did not complete its close cycle — "
                        "the door returned to the open position. "
                        "Check for an obstruction or external stop."
                    ),
                )

            elif self._commanded_direction == "open" and self._is_closed:
                # Was opening but door returned to closed limit — stopped/reversed
                # externally.
                _LOGGER.info(
                    "%s returned to closed limit during open — incomplete open cycle "
                    "(external stop detected via sensor)",
                    self.name,
                )
                self._cancel_timeout()
                self._detail_state = DETAIL_STATE_CLOSED
                self._operation_start = None
                self._commanded_direction = None
                self._manual_start_ts = None
                self._manual_start_timeout = None
                self._set_fault(FAULT_INCOMPLETE_OPEN)
                self._fire_alert(
                    alert_type="incomplete_open",
                    message=(
                        f"{self.name} did not complete its open cycle — "
                        "the door returned to the closed position. "
                        "Check for an obstruction or external stop."
                    ),
                )

        # --- No HA command — manual / physical-button operation ---
        else:
            if self._sensor_mode == SENSOR_MODE_DUAL:
                # Door left a limit — start timing and capture the applicable
                # timeout threshold at this moment (Option C).
                if prev_closed and not self._is_closed:
                    self._manual_start_ts = now
                    self._manual_start_timeout = self._learner.close_timeout
                elif prev_open and not self._is_open:
                    self._manual_start_ts = now
                    self._manual_start_timeout = self._learner.open_timeout

                # Helper: check whether a stale timestamp should be discarded
                # (Option B — stale cleanup, Option C — threshold check).
                def _manual_elapsed_valid(elapsed: float, timeout: Optional[float]) -> bool:
                    if timeout is not None and elapsed > timeout:
                        _LOGGER.warning(
                            "%s manual timing discarded: %.1fs exceeds threshold %.1fs "
                            "(interrupted cycle or stale timestamp).",
                            self.name, elapsed, timeout,
                        )
                        return False
                    return True

                # Door arrived at closed limit
                if self._is_closed and self._manual_start_ts is not None:
                    elapsed = now - self._manual_start_ts
                    timeout = self._manual_start_timeout
                    self._manual_start_ts = None
                    self._manual_start_timeout = None
                    if _manual_elapsed_valid(elapsed, timeout):
                        self._learner.record_close(elapsed)
                        _LOGGER.info("%s manual close: %.2fs", self.name, elapsed)
                        self.hass.async_create_task(self._on_close_complete(elapsed, manual=True))
                    else:
                        # Elapsed exceeded threshold — treat as incomplete close
                        self._set_fault(FAULT_INCOMPLETE_CLOSE)

                # Door arrived at open limit
                elif self._is_open and self._manual_start_ts is not None:
                    elapsed = now - self._manual_start_ts
                    timeout = self._manual_start_timeout
                    self._manual_start_ts = None
                    self._manual_start_timeout = None
                    if _manual_elapsed_valid(elapsed, timeout):
                        self._learner.record_open(elapsed)
                        _LOGGER.info("%s manual open: %.2fs", self.name, elapsed)
                        self.hass.async_create_task(self._on_open_complete(elapsed, manual=True))
                    else:
                        # Elapsed exceeded threshold — treat as incomplete open
                        self._set_fault(FAULT_INCOMPLETE_OPEN)

                # Door returned to its starting limit without reaching the other —
                # incomplete cycle. Also covers Option B: if the timestamp is stale
                # from a previous interrupted cycle, discard it here.
                elif self._manual_start_ts is not None:
                    elapsed = now - self._manual_start_ts
                    timeout = self._manual_start_timeout
                    if self._is_closed and prev_closed:
                        self._manual_start_ts = None
                        self._manual_start_timeout = None
                        self._set_fault(FAULT_INCOMPLETE_OPEN)
                    elif self._is_open and prev_open:
                        self._manual_start_ts = None
                        self._manual_start_timeout = None
                        self._set_fault(FAULT_INCOMPLETE_CLOSE)
                    elif timeout is not None and elapsed > timeout:
                        # Option B: timestamp is stale — door was stopped mid-travel
                        # long ago and never arrived. Discard silently.
                        _LOGGER.warning(
                            "%s discarding stale manual_start_ts (%.1fs old, "
                            "threshold %.1fs). Door was likely stopped mid-travel.",
                            self.name, elapsed, timeout,
                        )
                        self._manual_start_ts = None
                        self._manual_start_timeout = None

            else:
                # Single sensor — fire event on state change only
                if prev_closed and not self._is_closed:
                    self._fire_event(EVENT_RDG_OPERATED, {
                        "direction": "open", "manual": True, "elapsed": None
                    })
                elif (prev_closed is False or prev_open) and self._is_closed:
                    self._fire_event(EVENT_RDG_OPERATED, {
                        "direction": "close", "manual": True, "elapsed": None
                    })

        self.async_write_ha_state()

    # ------------------------------------------------------------------
    # Post-operation processing
    # ------------------------------------------------------------------

    async def _on_open_complete(self, elapsed: float, manual: bool) -> None:
        await self._save_timing()
        await self._alarm_off()

        self._clear_fault(FAULT_TIMEOUT_OPEN)
        self._clear_fault(FAULT_INCOMPLETE_OPEN)
        self._clear_fault(FAULT_SLOWDOWN_OPEN)

        self._update_diag(DIAG_LAST_OPEN_DURATION, round(elapsed, 2))
        self._update_diag(DIAG_MEAN_OPEN, round(self._learner.learned_open_mean, 2))

        self._fire_event(EVENT_RDG_OPERATED, {
            "direction": "open",
            "manual": manual,
            "elapsed": round(elapsed, 2),
            "learned_mean": round(self._learner.learned_open_mean, 2),
        })

        if self._learner.check_slowdown_open():
            self._set_fault(FAULT_SLOWDOWN_OPEN)
            self._fire_alert(
                alert_type="slowdown_open",
                message=(
                    f"{self.name} is opening progressively slower than normal "
                    f"(current average {self._learner.learned_open_mean:.1f}s). "
                    "Check mechanism for wear and lubrication."
                ),
            )

    async def _on_close_complete(self, elapsed: float, manual: bool) -> None:
        await self._save_timing()
        await self._alarm_off()

        self._clear_fault(FAULT_TIMEOUT_CLOSE)
        self._clear_fault(FAULT_INCOMPLETE_CLOSE)
        self._clear_fault(FAULT_FAST_CLOSE)
        self._clear_fault(FAULT_SLOWDOWN_CLOSE)

        self._update_diag(DIAG_LAST_CLOSE_DURATION, round(elapsed, 2))
        self._update_diag(DIAG_MEAN_CLOSE, round(self._learner.learned_close_mean, 2))

        self._fire_event(EVENT_RDG_OPERATED, {
            "direction": "close",
            "manual": manual,
            "elapsed": round(elapsed, 2),
            "learned_mean": round(self._learner.learned_close_mean, 2),
        })

        if self._learner.check_spring_fault(elapsed):
            self._set_fault(FAULT_FAST_CLOSE)
            self._fire_alert(
                alert_type="fast_close",
                message=(
                    f"{self.name} closed unexpectedly quickly ({elapsed:.1f}s vs "
                    f"average {self._learner.learned_close_mean:.1f}s). "
                    "This may indicate a spring or counterbalance failure — "
                    "inspect before next use."
                ),
            )

        if self._learner.check_slowdown_close():
            self._set_fault(FAULT_SLOWDOWN_CLOSE)
            self._fire_alert(
                alert_type="slowdown_close",
                message=(
                    f"{self.name} is closing progressively slower than normal "
                    f"(current average {self._learner.learned_close_mean:.1f}s). "
                    "Check mechanism for wear and lubrication."
                ),
            )

    # ------------------------------------------------------------------
    # Timeout
    # ------------------------------------------------------------------

    def _schedule_timeout(self, timeout: float) -> None:
        self._cancel_timeout()
        self._timeout_task = self.hass.async_create_task(self._timeout_handler(timeout))

    def _cancel_timeout(self) -> None:
        if self._timeout_task and not self._timeout_task.done():
            self._timeout_task.cancel()
        self._timeout_task = None

    async def _timeout_handler(self, timeout: float) -> None:
        await asyncio.sleep(timeout)

        direction = self._commanded_direction
        elapsed = round(time.monotonic() - self._operation_start, 1) if self._operation_start else timeout

        if direction == "open":
            self._detail_state = DETAIL_STATE_ERROR_OPEN
            fault_key = FAULT_TIMEOUT_OPEN
            msg = (
                f"{self.name} failed to open within {timeout:.0f}s "
                f"(elapsed {elapsed}s). Check for obstruction or mechanical fault."
            )
        else:
            self._detail_state = DETAIL_STATE_ERROR_CLOSE
            fault_key = FAULT_TIMEOUT_CLOSE
            msg = (
                f"{self.name} failed to close within {timeout:.0f}s "
                f"(elapsed {elapsed}s). Check for obstruction or mechanical fault."
            )

        self._operation_start = None
        self._commanded_direction = None
        await self._alarm_off()
        self._set_fault(fault_key)
        self.async_write_ha_state()
        self._fire_alert(alert_type=f"timeout_{direction}", message=msg)

    # ------------------------------------------------------------------
    # Door state resolution
    # ------------------------------------------------------------------

    def _refresh_door_state(self, initial: bool = False) -> None:
        if self._sensor_mode == SENSOR_MODE_SINGLE:
            self._resolve_single()
        else:
            self._resolve_dual()

        if self._operation_start is None:
            if self._is_closed:
                self._detail_state = DETAIL_STATE_CLOSED
                if not initial:
                    self._is_open = False
            elif self._is_open:
                self._detail_state = DETAIL_STATE_OPEN
                if not initial:
                    self._is_closed = False
            elif initial:
                self._detail_state = DETAIL_STATE_UNKNOWN

    def _resolve_single(self) -> None:
        raw = self.hass.states.get(self._sensor_entity)
        if raw is None or raw.state in ("unavailable", "unknown"):
            self._is_closed = None
            self._is_open = None
            return
        closed = raw.state == self._sensor_closed_state
        self._is_closed = closed
        if self._operation_start is None:
            self._is_open = not closed

    def _resolve_dual(self) -> None:
        cs = self.hass.states.get(self._sensor_closed_entity)
        os_ = self.hass.states.get(self._sensor_open_entity)
        self._is_closed = (
            cs.state == self._sensor_closed_state
            if cs and cs.state not in ("unavailable", "unknown")
            else None
        )
        self._is_open = (
            os_.state == self._sensor_open_state
            if os_ and os_.state not in ("unavailable", "unknown")
            else None
        )

    # ------------------------------------------------------------------
    # Child sensor helpers
    # ------------------------------------------------------------------

    def _set_fault(self, key: str) -> None:
        sensor = self._fault_sensors.get(key)
        if sensor is not None:
            sensor.set_fault(True)

    def _clear_fault(self, key: str) -> None:
        sensor = self._fault_sensors.get(key)
        if sensor is not None:
            sensor.set_fault(False)

    def _update_diag(self, key: str, value: float) -> None:
        sensor = self._diag_sensors.get(key)
        if sensor is not None:
            sensor.update_value(value)

    # ------------------------------------------------------------------
    # Event helpers
    # ------------------------------------------------------------------

    def _fire_event(self, event_type: str, data: dict) -> None:
        self.hass.bus.async_fire(event_type, {"entity_id": self.entity_id, **data})

    def _fire_alert(self, alert_type: str, message: str) -> None:
        self._last_alert = message
        self.async_write_ha_state()
        _LOGGER.warning("RDG alert [%s]: %s", alert_type, message)
        self._fire_event(EVENT_RDG_ALERT, {
            "alert_type": alert_type,
            "message": message,
            "detail_state": self._detail_state,
        })

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    async def _save_timing(self) -> None:
        await self._store.async_save(self._learner.to_dict())
