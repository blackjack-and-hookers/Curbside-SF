"""Evaluate posted recurring schedules in San Francisco civil time."""

from datetime import datetime, timedelta
from math import ceil
from zoneinfo import ZoneInfo

SF = ZoneInfo("America/Los_Angeles")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SIDE = {
    "N": "North",
    "S": "South",
    "E": "East",
    "W": "West",
    "NE": "NorthEast",
    "NW": "NorthWest",
    "SE": "SouthEast",
    "SW": "SouthWest",
}


def minutes(clock):
    hour, minute = map(int, clock.split(":")[:2])
    return hour * 60 + minute


def datepart(value):
    return (value or "")[:10].replace("/", "-")


def schedule(row, *, meter=False):
    if meter:
        day = row["dayofweek"].lower()
        return (
            datepart(row["startdate"]),
            datepart(row["enddate"]),
            {d for d in DAYS if d.startswith(day)},
            set(),
            minutes(row["starttime"]),
            minutes(row["endtime"]),
        )
    weeks = set((row.get("weeks_of_month") or "").split(",")) - {""}
    end = minutes(row["time_of_day_end"])
    return (
        datepart(row["start_date"]),
        datepart(row["end_date"]),
        set((row["days_of_week"] or "").lower().split(",")),
        weeks,
        minutes(row["time_of_day_start"]),
        1440 if end == 1439 else end,
    )


def applies(schedule_spec, local):
    start, end, days, weeks, a, b = schedule_spec
    clock = local.hour * 60 + local.minute
    day = local.date()
    if b < a and clock < b:
        day -= timedelta(days=1)
        clock += 1440
    if b < a:
        b += 1440
    return (
        a <= clock < b
        and DAYS[day.weekday()] in days
        and (not weeks or str((day.day - 1) // 7 + 1) in weeks)
        and (not start or start <= day.isoformat())
        and (not end or end >= day.isoformat())
    )


def time_label(stamp):
    return datetime.fromtimestamp(stamp, SF).strftime("%a %-I:%M %p")


def windows(start, custom):
    local = datetime.fromtimestamp(start, SF)
    morning = local.replace(hour=8, minute=0, second=0, microsecond=0)
    if morning <= local:
        morning += timedelta(days=1)
    return {
        "now": 1,
        "four": 240,
        "eight": 480,
        "overnight": int((morning.timestamp() - start) // 60),
        "custom": custom,
    }


def classify(rule):
    category = rule["policy_category"]
    activity = rule["activity"]
    if category == "Residential Permit Parking":
        # These rows describe the permit-holder exception. The general parking
        # policy supplies the visitor limit when one exists.
        return "permit"
    if activity in ("no stopping", "no parking", "loading") or category in {
        "Driveway",
        "Crosswalk",
        "Accessible Parking",
        "Motorcycle Parking",
        "Car Share Parking",
        "Special Permit Parking",
        "Bikeshare Parking",
        "Taxi Stand",
    }:
        return "stop"
    if (
        category == "General Parking"
        and activity == "parking"
        and rule.get("vehicle_type") in (None, "NONE", "passenger")
    ):
        if any(
            rule.get(key)
            for key in (
                "designated_period",
                "designated_period_except",
                "days_of_month",
                "months",
            )
        ):
            return "unknown"
        return "allow"
    return "unknown"


def safe_parking(
    rules, sweeps, meter_rows, has_meter, start, custom, paid, parked, holidays=None
):
    holidays = holidays or {}
    notices = {}
    periods = []
    incomplete = False
    for rule in rules:
        try:
            spec = schedule(rule)
            limit = float(rule["max_stay"] or 0)
            unit = rule["max_stay_unit"]
            if unit == "hour":
                limit *= 60
            if limit and unit not in {"hour", "minute", "min"}:
                raise ValueError("unrecognized time unit")
            periods.append(
                (
                    spec,
                    classify(rule),
                    rule["label"] or rule["policy_category"],
                    limit,
                    rule["paid_parking_flag"] == "true",
                )
            )
        except (TypeError, ValueError, AttributeError):
            incomplete = True
    for row in sweeps:
        days = {d for d in DAYS if (row["weekday"] or "").lower().startswith(d)}
        weeks = {str(i) for i in range(1, 6) if row["week" + str(i)] == "1"}
        if days and weeks:
            spec = (
                "",
                "",
                days,
                weeks,
                int(row["fromhour"]) * 60,
                int(row["tohour"]) * 60,
            )
            periods.append(
                (spec, "stop", "Street sweeping · " + row["fullname"], 0, False)
            )
    meters = []
    for row in meter_rows:
        try:
            meters.append(
                (
                    schedule(row, meter=True),
                    row["scheduletype"],
                    int(row["timelimitminutes"] or 0),
                )
            )
        except (TypeError, ValueError, AttributeError):
            incomplete = True
    first = {}
    limit_since = {}
    active_now = []
    # Schedules change on civil-clock boundaries. Walk elapsed minutes to
    # preserve DST semantics, evaluating the rules only when a verdict can change.
    scan_start = -min(parked, 4320)
    elapsed_changes = {scan_start, 0, paid, 4320 - parked}
    clock_changes = {0}
    for spec, *_ in [*periods, *meters]:
        clock_changes.update((spec[-2] % 1440, spec[-1] % 1440))
    previous_offset = None
    for offset in range(scan_start, 4321):
        stamp = start + offset * 60
        local = datetime.fromtimestamp(stamp, SF)
        utc_offset = local.utcoffset()
        changed_offset = utc_offset != previous_offset
        previous_offset = utc_offset
        if (
            offset not in elapsed_changes
            and local.hour * 60 + local.minute not in clock_changes
            and not changed_offset
        ):
            continue
        active = [r for spec, *r in periods if applies(spec, local)]
        meter = [(kind, limit) for spec, kind, limit in meters if applies(spec, local)]
        holiday = holidays.get(local.date().isoformat())
        holiday_check = False
        meter_holiday = bool(holiday and holiday["meters"] == "Not Enforced")
        if holiday:
            if offset >= 0:
                notices.setdefault(
                    local.date().isoformat(), {"offset": offset, **holiday}
                )
            is_night = local.hour < 6
            sweep_exempt = holiday["night" if is_night else "other"] == "Not Enforced"
            # On holiday exceptions, preserve safety prohibitions. Some permit,
            # sweeping and time-limit signs need an on-site check.
            adjusted = []
            for kind, label, limit, is_paid in active:
                name = label.lower()
                if sweep_exempt and any(
                    word in name for word in ("sweeping", "street cleaning")
                ):
                    holiday_check = True
                    continue
                if (
                    holiday["other"] == "Not Enforced"
                    and kind == "allow"
                    and not is_paid
                    and 0 < limit < 4320
                ):
                    holiday_check = True
                    limit = 0
                adjusted.append((kind, label, limit, is_paid))
            active = adjusted
        if offset == 0:
            active_now = [label for _, label, _, _ in active]
            active_now += [
                "Meter schedule · "
                + {
                    "OP": "holiday payment exception"
                    if meter_holiday
                    else "payment required",
                    "TOW": "tow-away",
                    "FREE": "free",
                    "PRE": "prepayment",
                    "ALT": "alternate schedule",
                }.get(k, k)
                for k, _ in meter
            ]
        allows = [r for r in active if r[0] == "allow"]
        blocked = [r[1] for r in active if r[0] == "stop"]
        if any(k == "TOW" for k, _ in meter):
            blocked.append("Meter tow-away period")
        limits = [r[2] for r in allows if r[2] > 0] + [
            v for k, v in meter if k == "OP" and v > 0
        ]
        current_limits = set(limits)
        # A limit that starts later in the stay runs from its activation.
        # Adjacent rules with the same limit share the same clock.
        limit_since = {
            limit: limit_since.get(limit, offset) for limit in current_limits
        }
        elapsed_changes.update(
            ceil(since + limit) for limit, since in limit_since.items()
        )
        if offset < 0:
            continue
        expired = [
            limit for limit, since in limit_since.items() if offset - since >= limit
        ]
        if parked + offset >= 4320:
            expired.append(4320)
        if expired:
            blocked.append(f"{int(min(expired))}-minute maximum stay")
        if blocked:
            first.setdefault("move", (offset, blocked[0]))
        paid_rule = any(r[3] for r in allows)
        paid_meter = any(k == "OP" for k, _ in meter)
        if (paid_rule or paid_meter) and not meter_holiday and paid <= offset:
            first.setdefault("pay", (offset, "Meter payment required"))
        if (
            holiday_check
            or incomplete
            or not allows
            or any(r[0] == "unknown" for r in active)
            or (has_meter and not meter)
            or any(k not in ("OP", "FREE", "PRE", "TOW") for k, _ in meter)
        ):
            first.setdefault("check", (offset, "Confirm the posted restrictions"))
        if (
            "move" in first
            and ("pay" in first or not has_meter and not any(p[4] for p in periods))
            and "check" in first
        ):
            break
    horizons = windows(start, custom)
    verdicts = {}
    for name, duration in horizons.items():
        verdicts[name] = next(
            (
                kind
                for kind in ("move", "check", "pay")
                if kind in first and first[kind][0] < duration
            ),
            "clear",
        )
    return {
        "windows": horizons,
        "holidays": list(notices.values()),
        "verdicts": verdicts,
        "active": list(dict.fromkeys(active_now)),
        "deadlines": {
            kind: {"in": offset, "time": time_label(start + offset * 60), "reason": why}
            for kind, (offset, why) in first.items()
        },
    }
