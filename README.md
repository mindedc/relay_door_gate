# Relay Door and Gate — Home Assistant Integration

A custom Home Assistant integration providing a fully-featured **cover entity** for garage doors, gates, and similar mechanisms, with heuristic timing learning, mechanical fault detection, and an event-driven alert system.

---

## Features

- **Standard HA cover entity** — works with all dashboards, automations, and voice assistants
- **Relay pulse mode** — switch ON → hold → OFF (configurable duration)
- **Button press mode** — calls `button.press` on smart opener button entities
- **Single or dual sensor** configuration with configurable polarity
- **Physical alarm** — optional siren/strobe before door movement (HA-commanded only)
- **Heuristic timing learning** using weekly-bucketed averages over a 6-week window
- **Three fault detectors**: timeout, fast close (spring fault), progressive slowdown (wear)
- **Event-driven alerts** — fires HA bus events; no lock-in to any notification service
- **Manual operation detection** — dual-sensor mode captures and learns from manual cycles
- **Timing data persisted** across HA restarts

---

## Installation

1. Copy `custom_components/relay_door_gate/` into your HA config directory at `/config/custom_components/relay_door_gate/`
2. Restart Home Assistant
3. Go to **Settings → Devices & Services → Add Integration** → search **Smart Cover**

---

## Configuration Flow

### Step 1 — Relay & Sensor Mode
- **Cover Name** — friendly name for the entity
- **Relay Mode** — *Relay pulse* or *Button press*
- **Sensor Configuration** — Single or Dual sensor
- **Physical Alarm on door motion** — toggle; if enabled, the alarm config step appears

### Step 2a — Relay Configuration *(pulse mode only)*
- **Relay Switch Entity** — the `switch.*` entity wired to your opener
- **Relay Pulse Duration** — how long to hold the relay ON (ms). Openers with a built-in cycle mode can use a very short pulse (50 ms) — they self-cycle after contact.

### Step 2b — Trigger Button *(button mode only)*
- **Trigger Button** — the `button.*` entity to press

### Step 3 — Sensor(s)
Polarity is set via radio buttons. No separate inversion flag needed.

**Single sensor:** one sensor + whether ON or OFF means "closed"

**Dual sensor:** separate closed-limit and open-limit sensors, each with their own polarity

### Step 4 — Physical Alarm *(only shown if alarm enabled in Step 1)*
- **Delay Before Door Activation** — warning duration before relay fires (ms)
- **Physical Motion Alarm Relay Entity** — `switch.*` for siren or strobe

### Step 5 — Timing and Notification
- **Initial Open/Close Time Estimates** — seed values before learning accumulates data (seconds)
- **Operation Timeout Threshold** — % over learned average before a timeout alert fires (default 10%)
- Four notification event toggles

---

## Notification System

Smart Cover does **not** call any notify service. It fires events on the HA event bus, and you wire those to whatever notification services or automations you want. This means:

- Send alerts to mobile push, SMS, email, Alexa, TTS, etc. — your choice
- Multiple targets can react to the same event
- Alert events can trigger other automations (flash a light, lock a door, etc.)
- No lock-in to any specific provider

### Event Types

| Event | When Fired |
|---|---|
| `relay_door_gate_operated` | Door opened or closed (if *notify on open/close* enabled) |
| `relay_door_gate_alert` | A fault condition detected (controlled by individual toggles) |

### Event Payloads

**`relay_door_gate_operated`**
```yaml
entity_id: cover.garage_door
direction: open        # or "close"
manual: false          # true if not commanded by HA
elapsed: 14.3          # seconds (null for manual in single-sensor mode)
learned_mean: 14.1     # current learned average
```

**`relay_door_gate_alert`**
```yaml
entity_id: cover.garage_door
alert_type: fast_close      # see table below
message: "Garage Door closed unexpectedly quickly..."
detail_state: closed
```

### Alert Types

| `alert_type` | Trigger | Toggle |
|---|---|---|
| `timeout_open` | Door failed to open in time | Notify if door fails to Open or Close |
| `timeout_close` | Door failed to close in time | Notify if door fails to Open or Close |
| `fast_close` | Close time anomalously fast — possible spring fault | Notify if door closes too quickly |
| `slowdown_open` | Multi-week upward trend in open time | Notify if motion slows |
| `slowdown_close` | Multi-week upward trend in close time | Notify if motion slows |

---

## Automation Examples

### Mobile push on any alert
```yaml
alias: Garage — Alert Push
trigger:
  - platform: event
    event_type: relay_door_gate_alert
action:
  - service: notify.mobile_app_your_phone
    data:
      title: "⚠ Garage Door Alert"
      message: "{{ trigger.event.data.message }}"
```

### Escalate spring-fault alert
```yaml
alias: Garage — Spring Fault
trigger:
  - platform: event
    event_type: relay_door_gate_alert
    event_data:
      alert_type: fast_close
action:
  - service: notify.mobile_app_your_phone
    data:
      title: "🚨 Check Garage Springs"
      message: "{{ trigger.event.data.message }}"
  - service: tts.speak
    target:
      entity_id: media_player.kitchen
    data:
      message: "Warning: the garage door spring may have failed."
```

### Log every open and close
```yaml
alias: Garage — Operation Log
trigger:
  - platform: event
    event_type: relay_door_gate_operated
action:
  - service: logbook.log
    data:
      name: Garage Door
      message: >
        {{ trigger.event.data.direction | capitalize }}
        in {{ trigger.event.data.elapsed }}s
        (avg {{ trigger.event.data.learned_mean }}s,
        manual: {{ trigger.event.data.manual }})
```

### Persistent notification for any alert
```yaml
alias: Garage — Persistent Alert
trigger:
  - platform: event
    event_type: relay_door_gate_alert
action:
  - service: persistent_notification.create
    data:
      title: "Smart Cover Alert"
      message: "{{ trigger.event.data.message }}"
      notification_id: "relay_door_gate_{{ trigger.event.data.alert_type }}"
```

---

## Entity Attributes

| Attribute | Description |
|---|---|
| `door_state_detail` | `closed`, `opening`, `open`, `closing`, `error_opening`, `error_closing`, `unknown` |
| `learned_open_time` | Weighted average open time in seconds |
| `learned_close_time` | Weighted average close time in seconds |
| `sample_count_open` | Total open timing samples collected |
| `sample_count_close` | Total close timing samples collected |
| `timing_confidence` | `seeded` / `low` / `medium` / `high` |
| `last_alert` | Text of the most recent alert |
| `operation_elapsed` | Duration of the last completed operation |

---

## How Timing Learning Works

Samples are grouped into **weekly buckets** (6 weeks of history). A weighted mean is computed across populated buckets — most recent week weighted highest.

**Why weekly buckets?** A door used several times a day generates dozens of samples a week. Weekly buckets provide 6 weeks of trend visibility regardless of usage frequency, without requiring any statistical configuration from the user.

**Slowdown detection** uses linear regression across weekly bucket means. If the per-week slope exceeds 15% of the mean, a slowdown alert fires — catching gradual wear that would be invisible in any short window.

**Spring-fault detection** compares each close time against the full sample distribution. A close more than 2.5 standard deviations below the mean triggers a fast-close alert.

**Timeout threshold** = `mean × (1 + error_pct / 100)`. At the default 10%, a 15-second door alerts at 16.5 seconds.

---

## Manual Operation Detection

In **dual-sensor mode**, timing is captured for manual operations — the integration timestamps when the door leaves a limit sensor and when it arrives at the opposite one. These samples feed the same model as HA-commanded operations.

In **single-sensor mode**, the state change is detected but timing cannot be measured, so manual operations do not contribute timing samples.

---

## Physical Alarm

The alarm fires **only for HA-commanded operations**. Local wall button or remote presses do not trigger it. The alarm relay closes at the start of the warning delay and opens when the door completes travel (or on stop/timeout).
