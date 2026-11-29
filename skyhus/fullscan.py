"""How often the client does a full scan of the online data (feature 0022).

In ``--monitor`` mode the client does a full scan each ``monitor_interval`` ×
``monitor_fullscan_frequency`` seconds (default 300 × 12 = 1 hour). The scan gets
the metadata of all items on OneDrive, also with a ``sync_list``. On a large
drive it takes many minutes of CPU time. The user interface calls it a "full check".

Skyhus writes only ``monitor_fullscan_frequency``. The value comes from the
choice and the ``monitor_interval`` of the account. ``0`` turns the scan off.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .activity import FullScan
from .config import write_config_value
from .discovery import read_config_value
from .progress import format_duration
from .service_state import format_when

KEY = "monitor_fullscan_frequency"
INTERVAL_KEY = "monitor_interval"
DEFAULT_FREQUENCY = 12
DEFAULT_INTERVAL = 300
MIN_INTERVAL = 300
"""The client enforces a minimum of 300 seconds for ``monitor_interval``."""
LONG_SCAN_SECONDS = 120
"""A full scan of this duration or longer gives the hint to check less frequently."""

HOURLY = "hourly"
DAILY = "daily"
WEEKLY = "weekly"
OFF = "off"
CUSTOM = ""


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    period: int
    """Seconds between 2 full scans. 0 for "Off"."""
    detail: str


CHOICES = (
    Choice(HOURLY, "Every hour", 3600, "The default of the client."),
    Choice(DAILY, "Every day", 86400, "Uses less power on a large drive."),
    Choice(WEEKLY, "Every week", 7 * 86400, "Uses the least power, and keeps a check each week."),
    Choice(OFF, "Off", 0, "Normal syncs continue. Only the safety net is off."),
)
_BY_KEY = {choice.key: choice for choice in CHOICES}


def _number(value: str | None, default: int) -> int:
    try:
        number = int((value or "").strip())
    except ValueError:
        return default
    return number if number >= 0 else default


@dataclass(frozen=True)
class Setting:
    interval: int
    """``monitor_interval`` in seconds, at least ``MIN_INTERVAL``."""
    frequency: int
    """``monitor_fullscan_frequency``. 0 means off."""

    @property
    def period(self) -> int:
        """Seconds between 2 full scans. 0 when the scan is off."""
        return self.interval * self.frequency

    @property
    def choice(self) -> str:
        """The key of the choice, or ``CUSTOM`` when the value is not 1 of the choices."""
        for choice in CHOICES:
            if frequency_for(choice.key, self.interval) == self.frequency:
                return choice.key
        return CUSTOM

    @property
    def label(self) -> str:
        choice = _BY_KEY.get(self.choice)
        return choice.label if choice is not None else period_label(self.period)


def read_setting(confdir: Path) -> Setting:
    interval = max(MIN_INTERVAL, _number(read_config_value(confdir, INTERVAL_KEY), DEFAULT_INTERVAL))
    return Setting(interval, _number(read_config_value(confdir, KEY), DEFAULT_FREQUENCY))


def frequency_for(choice: str, interval: int) -> int:
    """The value of ``monitor_fullscan_frequency`` for a choice."""
    period = _BY_KEY[choice].period
    if period == 0:
        return 0
    return max(1, round(period / max(MIN_INTERVAL, interval)))


def period_label(seconds: int) -> str:
    """"Off", "Every 45 min", "Every 2 h" or "Every 3 days"."""
    if seconds <= 0:
        return "Off"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"Every {minutes} min"
    hours = round(minutes / 60)
    if hours < 24 or hours % 24:
        return f"Every {hours} h"
    days = hours // 24
    return "Every day" if days == 1 else f"Every {days} days"


def write_frequency(confdir: Path, frequency: int) -> None:
    """Set ``monitor_fullscan_frequency``. The other lines of the config stay the same."""
    write_config_value(confdir, KEY, str(frequency), default=str(DEFAULT_FREQUENCY))


def status_text(setting: Setting, finished: list[FullScan], running: FullScan | None, now: datetime) -> str:
    """The detail line of the row "Full check"."""
    if running is not None:
        started = datetime.fromtimestamp(running.started)
        kind = "Resync running now" if running.resync else "Running now"
        return (f"{kind} · started {format_when(started, now)} · "
                f"{format_duration(now.timestamp() - running.started)}")
    if finished:
        last = finished[-1]
        kind = "Last check (resync)" if last.resync else "Last check"
        parts = [f"{kind}: {format_when(datetime.fromtimestamp(last.finished), now)}",
                 f"took {format_duration(last.duration)}"]
        if last.items is not None:
            parts.append(f"{last.items:,} items")
        if len(finished) > 1:
            parts.append(f"{len(finished)} in 24 h")
        return " · ".join(parts)
    if setting.frequency == 0:
        return f"Normal syncs continue every {format_duration(setting.interval)}"
    return "No full check in the last 24 hours"


def hint_text(setting: Setting, finished: list[FullScan]) -> str:
    """The hint to check less frequently, or empty."""
    if not finished or setting.frequency == 0 or setting.period >= 86400:
        return ""
    duration = finished[-1].duration or 0
    if duration < LONG_SCAN_SECONDS:
        return ""
    return f"The last full check took {format_duration(duration)}. A daily check uses less power."
