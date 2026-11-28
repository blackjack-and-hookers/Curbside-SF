from datetime import datetime

import duckdb
import pytest

from history import history
from parking import SF, safe_parking, windows


def rule(**kwargs):
    base = {
        "policy_category": "General Parking",
        "activity": "parking",
        "label": "General parking",
        "start_date": None,
        "end_date": None,
        "days_of_week": "mon,tue,wed,thu,fri,sat,sun",
        "time_of_day_start": "00:00",
        "time_of_day_end": "23:59",
        "max_stay": "72",
        "max_stay_unit": "hour",
        "paid_parking_flag": "false",
    }
    return base | kwargs


def stamp(t):
    return int(datetime.fromisoformat(t).replace(tzinfo=SF).timestamp())


def guide(rules, start="2026-11-10T10:00", paid=0, parked=0, meters=None):
    return safe_parking(
        rules, [], meters or [], bool(meters), stamp(start), 120, paid, parked
    )


def test_payment_does_not_override_time_limit():
    r = guide([rule(max_stay="2", paid_parking_flag="true")], paid=90)
    assert r["verdicts"]["now"] == "clear"
    assert r["deadlines"]["pay"]["in"] == 90
    assert r["deadlines"]["move"]["in"] == 120
    assert r["verdicts"]["custom"] == "pay"


def test_restriction_anywhere_inside_a_stay_and_half_open_boundary():
    no = rule(
        activity="no stopping",
        policy_category="No Parking",
        label="Tow away",
        time_of_day_start="12:00",
        time_of_day_end="13:30",
    )
    r = guide([rule(), no])
    assert r["deadlines"]["move"]["in"] == 120
    assert r["verdicts"]["custom"] == "clear" and r["verdicts"]["four"] == "move"


def test_uncovered_and_permit_only_are_conditional():
    assert guide([])["verdicts"]["now"] == "check"
    assert (
        guide([rule(policy_category="Residential Permit Parking")])["verdicts"]["now"]
        == "check"
    )


def test_overnight_sweep_only_applies_on_selected_weeks():
    sweep = rule(
        activity="no parking",
        policy_category="No Parking Some Time",
        days_of_week="mon",
        weeks_of_month="1",
        time_of_day_start="23:00",
        time_of_day_end="02:00",
    )
    assert guide([rule(), sweep], start="2026-11-03T01:00")["verdicts"]["now"] == "move"
    assert (
        guide([rule(), sweep], start="2026-11-10T01:00")["verdicts"]["now"] == "clear"
    )


@pytest.mark.parametrize(
    "start,minutes", [("2026-10-31T23:00", 600), ("2026-03-07T23:00", 480)]
)
def test_overnight_uses_elapsed_time(start, minutes):
    assert windows(stamp(start), 10)["overnight"] == minutes


def test_meter_history_filters_only_matching_parts_of_hour():
    db = duckdb.connect()
    db.execute(
        "CREATE TABLE events(lat DOUBLE,lon DOUBLE,weekday INT,minute INT,meter BOOLEAN)"
    )
    db.executemany(
        "INSERT INTO events VALUES (37.77,-122.4,?,?,?)",
        [
            (0, 1435, True),
            (0, 1410, True),
            (1, 2, True),
            (1, 10, True),
            (1, 6, False),
            (1, 25, True),
        ],
    )
    res = history(
        db, -122.4, 37.77, stamp("2026-11-09T23:55"), 20, "scope", 0, 23, True
    )
    assert (
        res["count"] == 3
        and res["total"] == 5
        and [b["count"] for b in res["bars"]] == [1, 2]
    )
    assert sum(c[2] for c in res["cells"]) == res["count"]


def test_time_limit_starts_at_opening():
    metered = rule(
        time_of_day_start="12:00",
        time_of_day_end="18:00",
        max_stay="2",
        paid_parking_flag="true",
    )
    result = guide([rule(), metered])
    assert result["deadlines"]["move"]["in"] == 240
    assert result["deadlines"]["pay"]["in"] == 120


def test_paid_meter_schedule_and_tow_apply_to_same_stay():
    base = {
        "dayofweek": "Tu",
        "startdate": "2026/01/01",
        "enddate": "2200/12/31",
        "timelimitminutes": "120",
    }
    schedule = [
        base | {"scheduletype": "OP", "starttime": "09:00", "endtime": "11:00"},
        base | {"scheduletype": "TOW", "starttime": "11:00", "endtime": "12:00"},
    ]
    result = guide([rule()], meters=schedule, paid=90)
    assert result["verdicts"]["now"] == "clear"
    assert result["deadlines"]["move"]["in"] == 60


def test_holiday_payment_exception_requires_official_table():
    day = stamp("2026-11-26T10:00")
    holidays = {
        "2026-11-26": {
            "name": "Thanksgiving",
            "meters": "Not Enforced",
            "night": "Not Enforced",
            "other": "Not Enforced",
        }
    }
    result = safe_parking(
        [rule(paid_parking_flag="true")], [], [], False, day, 10, 0, 0, holidays
    )
    assert (
        result["verdicts"]["now"] == "clear"
        and result["holidays"][0]["name"] == "Thanksgiving"
    )


def test_existing_stay_only_accumulates_time_while_limit_applies():
    timed = rule(time_of_day_start="09:00", time_of_day_end="18:00", max_stay="2")
    r = guide([rule(), timed], start="2026-11-10T10:00", parked=120)
    assert r["deadlines"]["move"]["in"] == 60
