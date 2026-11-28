"""Preserve citation scope and calendar denominators across the two app runtimes."""

from datetime import date, datetime

from citation_stats import first_day, summarize
from parking import SF


def test_weekly_activity_crosses_midnight_once_per_session():
    start = int(datetime(2026, 11, 28, 23, 50, tzinfo=SF).timestamp())
    first, last = date(2016, 1, 1), date(2026, 11, 26)
    point = (-122.42, 37.77)
    previous_saturday = date(2026, 11, 21).toordinal()
    tickets = [
        (*point, previous_saturday, 1434, False, "RED"),
        (*point, previous_saturday + 1, 4, False, "RED"),
        (*point, previous_saturday, 1434, True, "METER"),
        (*point, previous_saturday, 1100, False, "RED"),
    ]
    result = summarize(
        tickets,
        *point,
        start,
        20,
        {"filter": "scope", "tickets": "type:RED", "month": "2026-11"},
        first,
        last,
        lambda x, y: True,
    )
    assert result["count"] == result["matched"] == 2
    assert result["trend"][-1] == ["2026-11", 2]
    assert result["risk"][0] == {
        "window": "30",
        "hits": 1,
        "sessions": 4,
        "percent": 25.0,
        "partial": False,
    }


def test_recent_only_archive_does_not_imply_zero_activity_in_uncovered_years():
    point = (-122.42, 37.77)
    start = int(datetime(2026, 11, 28, 10, tzinfo=SF).timestamp())
    first, last = date(2026, 9, 1), date(2026, 11, 26)
    result = summarize(
        [], *point, start, 60, {"filter": "hour"}, first, last, lambda *_: True
    )
    assert result["risk"][-1]["partial"] is True
    assert result["risk"][-1]["sessions"] == 86
    assert result["risk"][0]["sessions"] == 30
    assert first_day(date(1996, 1, 1), date(2024, 8, 30), "6m") == date(2024, 2, 29)
