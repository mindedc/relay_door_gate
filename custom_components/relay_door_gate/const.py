"""Constants for the Relay Door and Gate integration."""

DOMAIN = "relay_door_gate"

# ---------------------------------------------------------------------------
# Config keys — Step 1: Cover type and name (new first step)
# ---------------------------------------------------------------------------
CONF_COVER_DOMAIN = "cover_domain"   # "garage", "door", "gate"

# ---------------------------------------------------------------------------
# Config keys — Step 2: Relay & Sensor Mode
# ---------------------------------------------------------------------------
CONF_RELAY_MODE = "relay_mode"
CONF_PHYSICAL_ALARM_ENABLED = "physical_alarm_enabled"
CONF_SENSOR_MODE = "sensor_mode"

# ---------------------------------------------------------------------------
# Config keys — Step 3a: Relay config (pulse mode)
# ---------------------------------------------------------------------------
CONF_RELAY_ENTITY = "relay_entity"
CONF_RELAY_PULSE_MS = "relay_pulse_ms"

# ---------------------------------------------------------------------------
# Config keys — Step 3b: Button config (button press mode)
# ---------------------------------------------------------------------------
CONF_BUTTON_ENTITY = "button_entity"

# ---------------------------------------------------------------------------
# Config keys — Step 4a/4b: Sensor config
# ---------------------------------------------------------------------------
CONF_SENSOR_ENTITY = "sensor_entity"
CONF_SENSOR_CLOSED_STATE = "sensor_closed_state"
CONF_SENSOR_CLOSED_ENTITY = "sensor_closed_entity"
CONF_SENSOR_OPEN_ENTITY = "sensor_open_entity"
CONF_SENSOR_OPEN_STATE = "sensor_open_state"

# ---------------------------------------------------------------------------
# Config keys — Step 5: Physical Alarm (only shown if alarm enabled)
# ---------------------------------------------------------------------------
CONF_PHYSICAL_ALARM_DELAY_S = "physical_alarm_delay_s"
CONF_PHYSICAL_ALARM_ENTITY = "physical_alarm_entity"

# ---------------------------------------------------------------------------
# Config keys — Step 6: Timing & Notification
# ---------------------------------------------------------------------------
CONF_INITIAL_OPEN_TIME = "initial_open_time"
CONF_INITIAL_CLOSE_TIME = "initial_close_time"
CONF_ERROR_PCT = "error_pct"
CONF_DEBOUNCE_MS = "debounce_ms"

# ---------------------------------------------------------------------------
# Cover domain values
# ---------------------------------------------------------------------------
COVER_DOMAIN_GARAGE = "garage"
COVER_DOMAIN_DOOR = "door"
COVER_DOMAIN_GATE = "gate"

# ---------------------------------------------------------------------------
# Relay / sensor mode values
# ---------------------------------------------------------------------------
RELAY_MODE_PULSE = "pulse"
RELAY_MODE_BUTTON = "button"
SENSOR_MODE_SINGLE = "single"
SENSOR_MODE_DUAL = "dual"

# ---------------------------------------------------------------------------
# Operational defaults
# ---------------------------------------------------------------------------
DEFAULT_COVER_DOMAIN = COVER_DOMAIN_GARAGE
DEFAULT_RELAY_MODE = RELAY_MODE_PULSE
DEFAULT_RELAY_PULSE_MS = 500
DEFAULT_PHYSICAL_ALARM_ENABLED = False
DEFAULT_PHYSICAL_ALARM_DELAY_S = 3
DEFAULT_SENSOR_MODE = SENSOR_MODE_SINGLE
DEFAULT_INITIAL_OPEN_TIME = 20.0
DEFAULT_INITIAL_CLOSE_TIME = 20.0
DEFAULT_ERROR_PCT = 10
DEFAULT_DEBOUNCE_MS = 1000

# ---------------------------------------------------------------------------
# Analytics constants (not user-configurable)
# ---------------------------------------------------------------------------
NUM_WEEKLY_BUCKETS = 6
MIN_BUCKET_SAMPLES = 3
MIN_BUCKETS_FOR_TREND = 3
FAST_CLOSE_SIGMA = 2.5
SLOWDOWN_TREND_PCT = 15

# ---------------------------------------------------------------------------
# Entity state attributes
# ---------------------------------------------------------------------------
ATTR_DOOR_STATE_DETAIL = "door_state_detail"
ATTR_LEARNED_OPEN_TIME = "learned_open_time"
ATTR_LEARNED_CLOSE_TIME = "learned_close_time"
ATTR_SAMPLE_COUNT_OPEN = "sample_count_open"
ATTR_SAMPLE_COUNT_CLOSE = "sample_count_close"
ATTR_LAST_ALERT = "last_alert"
ATTR_TIMING_CONFIDENCE = "timing_confidence"
ATTR_OPERATION_ELAPSED = "operation_elapsed"

# ---------------------------------------------------------------------------
# Detailed door states
# ---------------------------------------------------------------------------
DETAIL_STATE_CLOSED = "closed"
DETAIL_STATE_OPENING = "opening"
DETAIL_STATE_OPEN = "open"
DETAIL_STATE_CLOSING = "closing"
DETAIL_STATE_ERROR_OPEN = "error_opening"
DETAIL_STATE_ERROR_CLOSE = "error_closing"
DETAIL_STATE_UNKNOWN = "unknown"

# ---------------------------------------------------------------------------
# HA event types
# ---------------------------------------------------------------------------
EVENT_RDG_ALERT    = f"{DOMAIN}_alert"
EVENT_RDG_OPERATED = f"{DOMAIN}_operated"

# ---------------------------------------------------------------------------
# Coordinator data key
# ---------------------------------------------------------------------------
COORDINATOR_KEY = "coordinator"

# ---------------------------------------------------------------------------
# Fault binary sensor unique_id suffixes
# ---------------------------------------------------------------------------
FAULT_TIMEOUT_OPEN       = "fault_timeout_open"
FAULT_TIMEOUT_CLOSE      = "fault_timeout_close"
FAULT_INCOMPLETE_OPEN    = "fault_incomplete_open"
FAULT_INCOMPLETE_CLOSE   = "fault_incomplete_close"
FAULT_FAST_CLOSE         = "fault_fast_close"
FAULT_SLOWDOWN_OPEN      = "fault_slowdown_open"
FAULT_SLOWDOWN_CLOSE     = "fault_slowdown_close"

# ---------------------------------------------------------------------------
# Diagnostic sensor unique_id suffixes
# ---------------------------------------------------------------------------
DIAG_LAST_OPEN_DURATION  = "diag_last_open_duration"
DIAG_LAST_CLOSE_DURATION = "diag_last_close_duration"
DIAG_MEAN_OPEN           = "diag_mean_open"
DIAG_MEAN_CLOSE          = "diag_mean_close"

# ---------------------------------------------------------------------------
# Button unique_id suffix
# ---------------------------------------------------------------------------
BTN_RESET_SLOWDOWN = "btn_reset_slowdown"
