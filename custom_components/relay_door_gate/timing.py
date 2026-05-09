"""Heuristic timing learner for Smart Cover.

Uses a weekly-bucket model:
  - Samples are accumulated into the current week's bucket.
  - Up to NUM_WEEKLY_BUCKETS weeks of history are kept.
  - Trend analysis compares recent bucket means against earlier ones.

This makes wear detection meaningful (slow degradation over weeks) and
removes the need to expose statistical parameters to the user.

Also provides:
  - Per-direction weighted mean from recent buckets (most recent weighted highest)
  - Timeout threshold  = mean × (1 + error_pct / 100)
  - Spring-fault detection: a close time significantly below the mean (fast drop)
  - Slowdown detection: upward trend across weekly bucket means
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

_LOGGER = logging.getLogger(__name__)

SECONDS_PER_WEEK = 7 * 24 * 3600


@dataclass
class WeeklyBucket:
    """Holds timing samples for one calendar week."""
    week_start: float          # Unix timestamp of Monday 00:00 for this week
    samples: List[float] = field(default_factory=list)

    @property
    def mean(self) -> Optional[float]:
        return sum(self.samples) / len(self.samples) if self.samples else None

    @property
    def count(self) -> int:
        return len(self.samples)

    def to_dict(self) -> dict:
        return {"week_start": self.week_start, "samples": self.samples}

    @classmethod
    def from_dict(cls, d: dict) -> "WeeklyBucket":
        return cls(week_start=float(d["week_start"]), samples=list(d.get("samples", [])))


def _week_start(ts: float) -> float:
    """Return the Unix timestamp of Monday 00:00 UTC for the week containing ts."""
    import datetime
    dt = datetime.datetime.utcfromtimestamp(ts)
    monday = dt - datetime.timedelta(days=dt.weekday())
    monday_midnight = monday.replace(hour=0, minute=0, second=0, microsecond=0)
    return monday_midnight.timestamp()


class DirectionLearner:
    """Tracks timing for one direction (open or close) using weekly buckets."""

    def __init__(
        self,
        initial_time: float,
        num_buckets: int,
        min_bucket_samples: int,
        min_buckets_for_trend: int,
        error_pct: float,
        fast_sigma: float,
        slowdown_trend_pct: float,
    ) -> None:
        self._initial = initial_time
        self._num_buckets = num_buckets
        self._min_bucket_samples = min_bucket_samples
        self._min_buckets_for_trend = min_buckets_for_trend
        self._error_pct = error_pct
        self._fast_sigma = fast_sigma
        self._slowdown_trend_pct = slowdown_trend_pct

        self._buckets: List[WeeklyBucket] = []

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def record(self, elapsed: float) -> None:
        """Add a timing sample to the current week's bucket.

        Defensive checks (Option A — hard cap):
          - Reject non-positive values.
          - Reject samples that exceed 5× the current mean. This prevents
            stale timestamps from corrupted or interrupted cycles from
            poisoning the learned average. The cap floor is 5× the initial
            seed so early cycles are not over-constrained.
        """
        if elapsed <= 0:
            return

        # Hard cap — 5× current mean, never lower than 5× the seed value
        cap = max(self._initial * 5.0, self.mean * 5.0)
        if elapsed > cap:
            _LOGGER.warning(
                "Rejecting implausible timing sample: %.1fs exceeds cap of %.1fs "
                "(current mean %.1fs). Likely caused by an interrupted cycle.",
                elapsed, cap, self.mean,
            )
            return

        now = time.time()
        ws = _week_start(now)

        # Find or create the current bucket
        if self._buckets and self._buckets[-1].week_start == ws:
            self._buckets[-1].samples.append(elapsed)
        else:
            self._buckets.append(WeeklyBucket(week_start=ws, samples=[elapsed]))
            if len(self._buckets) > self._num_buckets:
                self._buckets.pop(0)

        _LOGGER.debug(
            "Sample recorded: %.2fs  week_bucket=%s  bucket_n=%d",
            elapsed,
            ws,
            self._buckets[-1].count,
        )

    # ------------------------------------------------------------------
    # Learned mean
    # ------------------------------------------------------------------

    @property
    def mean(self) -> float:
        """Weighted mean across buckets — most recent bucket weighted highest."""
        valid = [b for b in self._buckets if b.count >= self._min_bucket_samples]
        if not valid:
            return self._initial
        weights = list(range(1, len(valid) + 1))  # older=1, newest=n
        total_w = sum(weights)
        return sum(w * b.mean for w, b in zip(weights, valid)) / total_w

    @property
    def timeout(self) -> float:
        return self.mean * (1.0 + self._error_pct / 100.0)

    @property
    def sample_count(self) -> int:
        return sum(b.count for b in self._buckets)

    @property
    def confidence(self) -> str:
        valid = [b for b in self._buckets if b.count >= self._min_bucket_samples]
        n = len(valid)
        if n == 0:
            return "seeded"
        if n < self._min_buckets_for_trend:
            return "low"
        if n < self._num_buckets // 2:
            return "medium"
        return "high"

    def is_overdue(self, elapsed: float) -> bool:
        return elapsed > self.timeout

    # ------------------------------------------------------------------
    # Anomaly detection
    # ------------------------------------------------------------------

    def check_fast(self, elapsed: float) -> bool:
        """True if elapsed is anomalously fast (spring-fault indicator)."""
        all_samples = [s for b in self._buckets for s in b.samples]
        if len(all_samples) < 5:
            return False
        mean = sum(all_samples) / len(all_samples)
        std = math.sqrt(sum((x - mean) ** 2 for x in all_samples) / (len(all_samples) - 1))
        if std == 0:
            return False
        return (elapsed - mean) / std < -self._fast_sigma

    def check_slowdown(self) -> bool:
        """True if bucket means show a significant upward trend."""
        valid = [b for b in self._buckets if b.count >= self._min_bucket_samples]
        if len(valid) < self._min_buckets_for_trend:
            return False

        means = [b.mean for b in valid]
        n = len(means)
        xs = list(range(n))
        mx = sum(xs) / n
        my = sum(means) / n
        if my == 0:
            return False

        num = sum((xs[i] - mx) * (means[i] - my) for i in range(n))
        den = sum((x - mx) ** 2 for x in xs)
        if den == 0:
            return False

        slope = num / den                      # seconds per week
        slope_pct = (slope / my) * 100.0      # % of mean per week
        _LOGGER.debug("Slowdown slope: %.3f s/week (%.1f%% of mean)", slope, slope_pct)
        return slope_pct > self._slowdown_trend_pct

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def reset_buckets(self) -> None:
        """Clear all weekly bucket data. Seed value and parameters are preserved."""
        self._buckets.clear()
        _LOGGER.debug("Bucket history cleared for direction learner")

    def to_dict(self) -> dict:
        return {
            "initial": self._initial,
            "num_buckets": self._num_buckets,
            "min_bucket_samples": self._min_bucket_samples,
            "min_buckets_for_trend": self._min_buckets_for_trend,
            "error_pct": self._error_pct,
            "fast_sigma": self._fast_sigma,
            "slowdown_trend_pct": self._slowdown_trend_pct,
            "buckets": [b.to_dict() for b in self._buckets],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "DirectionLearner":
        obj = cls(
            initial_time=d.get("initial", 20.0),
            num_buckets=d.get("num_buckets", 6),
            min_bucket_samples=d.get("min_bucket_samples", 3),
            min_buckets_for_trend=d.get("min_buckets_for_trend", 3),
            error_pct=d.get("error_pct", 10.0),
            fast_sigma=d.get("fast_sigma", 2.5),
            slowdown_trend_pct=d.get("slowdown_trend_pct", 15.0),
        )
        for bd in d.get("buckets", []):
            obj._buckets.append(WeeklyBucket.from_dict(bd))
        return obj


class TimingLearner:
    """Facade over two DirectionLearner instances (open + close)."""

    def __init__(
        self,
        initial_open: float,
        initial_close: float,
        num_buckets: int,
        min_bucket_samples: int,
        min_buckets_for_trend: int,
        error_pct: float,
        fast_close_sigma: float,
        slowdown_trend_pct: float,
    ) -> None:
        kwargs = dict(
            num_buckets=num_buckets,
            min_bucket_samples=min_bucket_samples,
            min_buckets_for_trend=min_buckets_for_trend,
            error_pct=error_pct,
            fast_sigma=fast_close_sigma,
            slowdown_trend_pct=slowdown_trend_pct,
        )
        self._open = DirectionLearner(initial_time=initial_open, **kwargs)
        self._close = DirectionLearner(initial_time=initial_close, **kwargs)

    def record_open(self, elapsed: float) -> None:
        self._open.record(elapsed)

    def record_close(self, elapsed: float) -> None:
        self._close.record(elapsed)

    @property
    def learned_open_mean(self) -> float:
        return self._open.mean

    @property
    def learned_close_mean(self) -> float:
        return self._close.mean

    @property
    def open_timeout(self) -> float:
        return self._open.timeout

    @property
    def close_timeout(self) -> float:
        return self._close.timeout

    def is_open_overdue(self, elapsed: float) -> bool:
        return self._open.is_overdue(elapsed)

    def is_close_overdue(self, elapsed: float) -> bool:
        return self._close.is_overdue(elapsed)

    def check_spring_fault(self, elapsed: float) -> bool:
        return self._close.check_fast(elapsed)

    def check_slowdown_open(self) -> bool:
        return self._open.check_slowdown()

    def check_slowdown_close(self) -> bool:
        return self._close.check_slowdown()

    def reset_slowdown_buckets(self) -> None:
        """Clear weekly bucket history for both directions.

        Resets only the data used for slowdown trend detection.
        Spring-fault detection (which uses a flat sample pool) is
        deliberately preserved — it reflects real hardware state.
        """
        self._open.reset_buckets()
        self._close.reset_buckets()

    @property
    def open_sample_count(self) -> int:
        return self._open.sample_count

    @property
    def close_sample_count(self) -> int:
        return self._close.sample_count

    @property
    def timing_confidence(self) -> str:
        # Use the lower-confidence direction as the overall indicator
        order = ["seeded", "low", "medium", "high"]
        oc = self._open.confidence
        cc = self._close.confidence
        return oc if order.index(oc) <= order.index(cc) else cc

    def to_dict(self) -> dict:
        return {"open": self._open.to_dict(), "close": self._close.to_dict()}

    @classmethod
    def from_dict(cls, d: dict) -> "TimingLearner":
        # Reconstruct via from_dict on each direction learner
        obj = cls.__new__(cls)
        obj._open = DirectionLearner.from_dict(d.get("open", {}))
        obj._close = DirectionLearner.from_dict(d.get("close", {}))
        return obj
