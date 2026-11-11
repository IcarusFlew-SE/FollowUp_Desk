"""Clock safety: never send on the strength of a PC clock nobody has verified.

The rule is simple and strict: no verified clock, no sending. The PC clock is compared with
internet time (the HTTPS `Date` header of a few large sites, which needs no extra software or
account). Because the comparison is between UTC instants, and "today" is then computed in the
shop's configured time zone, a wrong PC date, a wrong PC time zone and a daylight-saving
change all fail safe.
"""
from __future__ import annotations

import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

TOLERANCE = timedelta(minutes=15)
_URLS = ("https://www.google.com", "https://www.cloudflare.com", "https://www.microsoft.com")


def fetch_network_time(urls: tuple[str, ...] = _URLS, timeout: float = 5.0) -> datetime | None:
    """Current UTC time according to the internet, or None if it cannot be determined."""
    for url in urls:
        try:
            request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "FollowUpDesk"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                header = response.headers.get("Date")
            if header:
                return parsedate_to_datetime(header).astimezone(timezone.utc)
        except Exception:
            continue
    return None


@dataclass(frozen=True)
class ClockCheck:
    ok: bool
    reason: str = ""


def check_clock(now_utc: datetime, network_utc: datetime | None,
                tolerance: timedelta = TOLERANCE) -> ClockCheck:
    if network_utc is None:
        return ClockCheck(False, "Cannot verify the PC clock (no internet). Nothing will be sent until it can be.")
    skew = abs(now_utc - network_utc)
    if skew > tolerance:
        minutes = int(skew.total_seconds() // 60)
        return ClockCheck(False, f"The PC clock differs from internet time by {minutes} minutes. "
                                 "Fix Date & Time in Windows settings. Nothing will be sent until then.")
    return ClockCheck(True)
