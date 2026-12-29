"""Authoritative server clock with UTC epoch seconds and Asia/Kolkata display/day helpers."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc


class Clock:
    """Interface for authoritative UTC epoch seconds."""

    def now_ts(self) -> int:
        raise NotImplementedError

    def monotonic(self) -> float:
        return time.monotonic()


class SystemClock(Clock):
    """Real system clock (authoritative UTC seconds)."""

    def now_ts(self) -> int:
        return int(time.time())


class FrozenClock(Clock):
    """Injectable deterministic clock for unit, boundary, and concurrency tests."""

    def __init__(self, initial_ts: int) -> None:
        self._lock = threading.Lock()
        self._ts = int(initial_ts)
        self._mono = 0.0

    def now_ts(self) -> int:
        with self._lock:
            return self._ts

    def monotonic(self) -> float:
        with self._lock:
            return self._mono

    def set(self, ts: int) -> None:
        with self._lock:
            self._ts = int(ts)

    def advance(self, seconds: int) -> int:
        with self._lock:
            self._ts += int(seconds)
            self._mono += float(seconds)
            return self._ts


def utc_to_ist_dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC).astimezone(IST)


def format_ist_display(ts: int) -> str:
    dt = utc_to_ist_dt(ts)
    return dt.strftime("%d %b %Y, %H:%M:%S IST")


def format_ist_short(ts: int) -> str:
    dt = utc_to_ist_dt(ts)
    return dt.strftime("%d %b %H:%M IST")


def ist_day_key(ts: int) -> str:
    """Return YYYY-MM-DD in Asia/Kolkata for the given UTC epoch second."""
    return utc_to_ist_dt(ts).strftime("%Y-%m-%d")


def ist_day_bounds_utc(ts: int) -> tuple[int, int]:
    """Return [start_utc, end_utc) for the Asia/Kolkata calendar day containing ts."""
    dt_ist = utc_to_ist_dt(ts)
    start_ist = datetime(dt_ist.year, dt_ist.month, dt_ist.day, 0, 0, 0, tzinfo=IST)
    end_ist = start_ist + timedelta(days=1)
    return int(start_ist.timestamp()), int(end_ist.timestamp())


def resolve_tomorrow_ist(now_ts: int) -> tuple[str, str]:
    """Return ('YYYYMMDD', 'DD Mon YYYY') for tomorrow in Asia/Kolkata."""
    dt_ist = utc_to_ist_dt(now_ts) + timedelta(days=1)
    return dt_ist.strftime("%Y%m%d"), dt_ist.strftime("%d %b %Y")


def resolve_today_ist(now_ts: int) -> tuple[str, str]:
    dt_ist = utc_to_ist_dt(now_ts)
    return dt_ist.strftime("%Y%m%d"), dt_ist.strftime("%d %b %Y")


def format_travel_date_display(yyyymmdd: str) -> str:
    dt = datetime.strptime(yyyymmdd, "%Y%m%d")
    return dt.strftime("%d %b %Y")


def is_valid_yyyymmdd(text: str) -> bool:
    if len(text) != 8 or not text.isdigit():
        return False
    try:
        datetime.strptime(text, "%Y%m%d")
        return True
    except ValueError:
        return False


def is_clock_plausible(ts: int) -> bool:
    """Sanity check against clearly unset RTC clocks on offline Pi boots (2025..2040)."""
    return 1735689600 <= ts <= 2208988800
