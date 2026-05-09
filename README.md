# Relay Door and Gate — Home Assistant Integration

A custom Home Assistant integration providing a fully-featured **cover entity** for garage doors, gates, and similar mechanisms, with heuristic timing learning, mechanical fault detection, and an event-driven alert system. Using sensors and relays are the most flexible and reliable way to interoperate with standard garage doors. The added beneift when using dual sensors is that faults can be detected, including a sudden or gradual change in opening speed indicating broken springs or a mechanism that needs lubrication.

I will publish a blueprint shortly that will make alerting on the various error states simple and easy.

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

## Physical Installation

Use of this integration is completely at the user's risk. Garage doors and gates can be heavy and dangerous, please use all due caution and assume that any time you are using an automated door for any reason it can be dangerous and life threatening.

The integration assumes you have a minimum of a single switch type entity that tracks state of the garage door. Typically this would be a reed or hall effect sensor and a magnet. This allows detection of open state, close state and either open -> close fault or close -> open fault depending on if the sensor is triggered in the open or closed state. When using two sensors, (one for open, one for closed) the integration can detect a failure to open or close as well as a slowdown in the average speed in either direction indicating a mechanical failure. 

To activate the garage door the integration will trigger a switch (presumably relay) for a defined number of miliseconds or if you have a relay that automatically re-opens it can trigger a push-button type entity. This is a dramatically safer configuration in the rare-but-not-impossible situation that communications with the relay is interrupted or home assistant crashes after the relay is triggered on but before it is triggered off. This could result in a condition where the trigger button is "held down" which may over-ride beam break and other safety sensors. 

In addition to the two options to trigger the garage door via output relay, there is an optional light/siren/buzzer relay that may be triggered on motion of the door with an integrated delay. This is required as a safety feature in some places. Please consult your local laws and regulations. 

Sensors can be any sensor such as reed or hall effect sensors connected to shelly modules, an ESPHome module, zigbee or zwave alarm sensors, etc. Relays can be any device that works with home assistant. Some devices have internal delays and cant achieve very fast pulses, however garage doors seem to be tolerant of longer presses to an extent. Examples of potential devices to use would be shelly modules, serial relay boards, Global Cache module, ESPHome driven relays, Zigbee and Zwave, etc.  The Alarm/Buzzer relay can be equally generic. 

Wire and test that the sensors and relays perform as expected before attempting to use them with the integration.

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
