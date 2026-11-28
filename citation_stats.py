"""Shared citation counts and historical block activity for Flask and Pyodide."""

import itertools
import math
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from parking import SF, time_label

MX, MY = 87900, 111000
RADIUS, CELL = 150, 30
LOOKBACKS = (
    ("30", 30, 0),
    ("90", 90, 0),
    ("6m", 0, 6),
    ("365", 0, 12),
    ("3y", 0, 36),
    ("5y", 0, 60),
    ("10y", 0, 120),
)
# Consistent citywide coverage starts in 2009. Sparse earlier records are
# retained in counts and charts, where there is no calendar denominator.
REGULAR_COVERAGE = date(2009, 1, 1).toordinal()


def cutoff(end, days, months):
    if days:
        return end - timedelta(days=days)
    year, month = divmod(end.year * 12 + end.month - 1 - months, 12)
    month += 1
    return date(year, month, min(end.day, monthrange(year, month)[1]))


def first_day(first, latest, lookback):
    for label, days, months in LOOKBACKS:
        if label == lookback:
            return max(first, cutoff(latest + timedelta(days=1), days, months))
    return first


def slot_window(start, duration):
    day_zero = datetime.fromtimestamp(start, SF).date()
    slots = {}
    buckets = {}
    for offset in range(duration):
        stamp = start + offset * 60
        local = datetime.fromtimestamp(stamp, SF)
        date_offset = (local.date() - day_zero).days
        item = buckets.setdefault(
            (local.date(), local.hour),
            {"start": time_label(stamp), "end": None, "count": 0},
        )
        item["end"] = time_label(stamp + 60)
        slots[local.weekday(), local.hour * 60 + local.minute] = (date_offset, item)
    return day_zero.weekday(), slots, list(buckets.values())


def activity(observed, latest, first, anchor_weekdays, crossover):
    """Count fully covered comparable dates with one or more block tickets."""
    coverage = max(REGULAR_COVERAGE, first)
    end = latest.toordinal()  # final publication date may end before midnight
    rows = []
    for label, days, months in LOOKBACKS:
        desired = cutoff(latest, days, months).toordinal()
        begin = max(coverage, desired)
        window_end = end - crossover
        sample = [d for d in range(begin, window_end) if (d - 1) % 7 in anchor_weekdays]
        hits = sum(d in observed for d in sample)
        rows.append(
            {
                "window": label,
                "hits": hits,
                "sessions": len(sample),
                "percent": round(100 * hits / len(sample), 1) if sample else None,
                "partial": begin > desired,
            }
        )
    return rows


def summarize(rows, lon, lat, start, duration, params, first, latest, on_block=None):
    """Rows contain longitude, latitude, ordinal issue day, minute, meter flag and code."""
    mode = params.get("filter", "scope")
    day = int(params.get("day", datetime.fromtimestamp(start, SF).weekday()))
    hour = int(params.get("hour", datetime.fromtimestamp(start, SF).hour))
    kind = params.get("tickets", "all")
    month = params.get("month") or ""
    exact_date = params.get("issue_date") or ""
    wanted_day = date.fromisoformat(exact_date).toordinal() if exact_date else None
    first_map = first_day(first, latest, params.get("history", "all")).toordinal()
    weekday, slots, bars = slot_window(start, duration)
    risk_days = (
        {weekday}
        if mode in ("total", "scope")
        else {day}
        if mode in ("day", "dayhour")
        else set(range(7))
    )
    crossover = (
        max(offset for offset, _ in slots.values()) if mode in ("total", "scope") else 0
    )
    hits = set()
    week = [[0] * 24 for _ in range(7)]
    cells = Counter()
    total = matched = 0
    trends = Counter()
    dates = {}
    blocks = {}
    for x, y, issue, minute, meter, code in rows:
        if (kind == "meter" and not meter) or (
            kind.startswith("type:") and code != kind[5:]
        ):
            continue
        dx, dy = (x - lon) * MX, (y - lat) * MY
        if dx * dx + dy * dy > RADIUS**2:
            continue
        w, h = (issue - 1) % 7, minute // 60
        slot = slots.get((w, minute))
        in_filter = (
            (mode == "scope" and slot is not None)
            or mode == "total"
            or (mode == "day" and w == day)
            or (mode == "hour" and h == hour)
            or (mode == "dayhour" and w == day and h == hour)
        )
        risk_match = slot is not None if mode in ("total", "scope") else in_filter
        if on_block is not None and risk_match and issue >= REGULAR_COVERAGE:
            key = (x, y)
            if key not in blocks:
                blocks[key] = on_block(x, y)
            if blocks[key]:
                hits.add(issue - slot[0] if mode in ("total", "scope") else issue)
        if issue < first_map:
            continue
        if issue not in dates:
            dates[issue] = date.fromordinal(issue).isoformat()[:7]
        if in_filter:
            trends[dates[issue]] += 1
        if (month and dates[issue] != month) or (wanted_day and issue != wanted_day):
            continue
        total += 1
        week[w][h] += 1
        if slot:
            slot[1]["count"] += 1
            matched += 1
        if in_filter:
            cells[math.floor(dx / CELL), math.floor(dy / CELL)] += 1
    # Keep explicit zeros between the first and latest covered months.
    current = date.fromordinal(first_map).replace(day=1)
    trend = []
    while current <= latest:
        key = current.isoformat()[:7]
        trend.append([key, trends[key]])
        current = cutoff(current, 0, -1)

    return {
        "cells": [
            [lon + (x + 0.5) * CELL / MX, lat + (y + 0.5) * CELL / MY, n]
            for (x, y), n in cells.items()
        ],
        "week": week,
        "days": [sum(d) for d in week],
        "hours": [sum(w[h] for w in week) for h in range(24)],
        "count": sum(cells.values()),
        "total": total,
        "radius": RADIUS,
        "cell": CELL,
        "bars": bars,
        "matched": matched,
        "peak": max(b["count"] for b in bars),
        "trend": trend,
        "risk": activity(hits, latest, first.toordinal(), risk_days, crossover)
        if on_block
        else [],
    }


def project(lon, lat, lines):
    best = (float("inf"), lon, lat)
    for line in lines:
        for a, b in itertools.pairwise(line):
            x, y = (a[0] - lon) * MX, (a[1] - lat) * MY
            dx, dy = (b[0] - a[0]) * MX, (b[1] - a[1]) * MY
            t = max(0, min(1, -(x * dx + y * dy) / (dx * dx + dy * dy or 1)))
            distance = math.hypot(x + t * dx, y + t * dy)
            if distance < best[0]:
                best = distance, a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
    return best


def segment_match(selected, nearby, project):
    """Assign a citation point to its closest mapped street segment."""
    block = selected[4]
    if not block:
        return None
    by_block = defaultdict(list)
    for zone in nearby:
        if zone[4]:
            by_block[zone[4]].extend(zone[7])
    if not by_block.get(block):
        return None

    def matches(x, y):
        distance = project(x, y, by_block[block])[0]
        return distance <= 22 and all(
            distance < project(x, y, lines)[0]
            for cnn, lines in by_block.items()
            if cnn != block
        )

    return matches
