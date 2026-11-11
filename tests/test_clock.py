import io
from datetime import datetime, timedelta, timezone

from followup_desk import clock
from tests.conftest import NOW


def test_matching_clock_is_ok():
    assert clock.check_clock(NOW, NOW + timedelta(seconds=40)).ok


def test_wrong_pc_date_is_refused():
    result = clock.check_clock(NOW + timedelta(days=3), NOW)
    assert not result.ok and "differs from internet time" in result.reason


def test_slightly_wrong_time_within_tolerance_is_accepted_but_hours_are_not():
    assert clock.check_clock(NOW, NOW + timedelta(minutes=10)).ok
    assert not clock.check_clock(NOW, NOW + timedelta(hours=2)).ok


def test_offline_means_no_verified_clock_and_no_sending():
    result = clock.check_clock(NOW, None)
    assert not result.ok and "no internet" in result.reason


class _Response(io.BytesIO):
    def __init__(self, date_header):
        super().__init__()
        self.headers = {"Date": date_header} if date_header else {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_network_time_is_read_from_the_http_date_header(monkeypatch):
    monkeypatch.setattr(clock.urllib.request, "urlopen",
                        lambda req, timeout: _Response("Wed, 14 Oct 2026 05:00:00 GMT"))
    assert clock.fetch_network_time() == datetime(2026, 10, 14, 5, 0, tzinfo=timezone.utc)


def test_network_time_falls_through_failed_hosts_and_gives_up_cleanly(monkeypatch):
    calls = []

    def flaky(req, timeout):
        calls.append(req.full_url)
        if len(calls) < 3:
            raise OSError("down")
        return _Response("Wed, 14 Oct 2026 05:00:00 GMT")

    monkeypatch.setattr(clock.urllib.request, "urlopen", flaky)
    assert clock.fetch_network_time() is not None and len(calls) == 3

    def dead(req, timeout):
        raise OSError("offline")

    monkeypatch.setattr(clock.urllib.request, "urlopen", dead)
    assert clock.fetch_network_time() is None
