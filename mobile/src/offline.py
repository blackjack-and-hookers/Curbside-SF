"""Offline map query used by both native clients, in a local Python worker."""

import itertools
import math
from collections import Counter
from datetime import date, datetime

from parking import SF, SIDE, safe_parking, time_label

MX, MY = 87900, 111000
OPPOSITE = {
    "N": "S",
    "S": "N",
    "W": "E",
    "E": "W",
    "NE": "SW",
    "SW": "NE",
    "NW": "SE",
    "SE": "NW",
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


def geometry(zone):
    return {"type": "MultiLineString", "coordinates": zone[7]}


def ticket_counts(rows, lon, lat, start, duration, mode, day, hour, meter, first):
    cells = Counter()
    week = [[0] * 24 for _ in range(7)]
    buckets = {}
    keys = {}
    days = {}
    for offset in range(duration):
        stamp = start + offset * 60
        t = datetime.fromtimestamp(stamp, SF)
        bucket = (t.date(), t.hour)
        item = buckets.setdefault(
            bucket, {"start": time_label(stamp), "end": None, "count": 0}
        )
        item["end"] = time_label(stamp + 60)
        keys[t.weekday(), t.hour * 60 + t.minute] = item
    total = 0
    for _, x, y, issue, minute, is_meter in rows:
        if issue < first or (meter and not is_meter):
            continue
        dx, dy = (x - lon) * MX, (y - lat) * MY
        if dx * dx + dy * dy > 150**2:
            continue
        if issue not in days:
            days[issue] = date.fromisoformat(issue).weekday()
        w = days[issue]
        h = minute // 60
        week[w][h] += 1
        total += 1
        bucket = keys.get((w, minute))
        if bucket:
            bucket["count"] += 1
        if {
            "total": True,
            "day": w == day,
            "hour": h == hour,
            "dayhour": w == day and h == hour,
            "scope": bucket is not None,
        }[mode]:
            cells[math.floor(dx / 30), math.floor(dy / 30)] += 1
    bars = list(buckets.values())
    return {
        "cells": [
            [lon + (x + 0.5) * 30 / MX, lat + (y + 0.5) * 30 / MY, n]
            for (x, y), n in cells.items()
        ],
        "week": week,
        "days": [sum(d) for d in week],
        "hours": [sum(w[h] for w in week) for h in range(24)],
        "count": sum(cells.values()),
        "total": total,
        "radius": 150,
        "cell": 30,
        "bars": bars,
        "matched": sum(b["count"] for b in bars),
        "peak": max(b["count"] for b in bars),
    }


def lookup(rows, meta, p):
    lon, lat = float(p["lon"]), float(p["lat"])
    zones = {r[1]: r for r in rows if r[0] == "z"}
    near = sorted((project(lon, lat, z[7]), i) for i, z in zones.items())
    if not near or near[0][0][0] > 35:
        raise ValueError("No mapped curb within 35 metres. Tap a San Francisco curb.")
    pick = zones[near[0][1]]
    picks = {"here": pick}
    for (dist, _, _), i in near:
        if dist > 450:
            break
        z = zones[i]
        if z[2] == pick[2] and z[4] == pick[4] and z[3] == OPPOSITE.get(pick[3]):
            picks.setdefault("opposite", z)
        for key, j in (("cross1", 5), ("cross2", 6)):
            if (
                z[2] == pick[j]
                and pick[2] in z[5:7]
                and (key == "cross1" or pick[5] != pick[6])
            ):
                picks.setdefault(key, z)
    z = picks.get(p.get("curb", "here"))
    if z is None:
        raise ValueError("This curb is unavailable in the offline map.")
    _, lon, lat = project(lon, lat, z[7])
    rules = [dict(zip(meta["ruleFields"], r)) for r in z[10]]
    sweeps = [dict(zip(meta["sweepFields"], r)) for r in z[11]]
    posts = sorted(
        (math.hypot((r[3] - lon) * MX, (r[4] - lat) * MY), r[1], r)
        for r in rows
        if r[0] == "m" and r[2] == z[2]
    )
    meter = None
    for d, _, m in posts:
        if d > 14:
            break
        matched = min(
            (project(m[3], m[4], zones[i][7])[0], i)
            for (dist, _, _), i in near
            if dist <= 480
        )
        if matched[1] == z[1] and matched[0] <= 6:
            meter = m
            break
    start = int(p.get("start", datetime.now(SF).timestamp())) // 60 * 60
    now = datetime.fromtimestamp(start, SF)
    schedules = [dict(zip(meta["meterFields"], r)) for r in meter[5]] if meter else []
    guide = safe_parking(
        rules,
        sweeps,
        schedules,
        bool(meter),
        start,
        int(p["custom"]),
        max(0, (int(p["paid_until"]) - start) // 60),
        int(p["parked"]),
        meta["holidays"],
    )
    weekday = int(p.get("day", now.weekday()))
    hour = int(p.get("hour", now.hour))
    first = meta["first"]
    tickets = ticket_counts(
        (r for r in rows if r[0] == "t"),
        lon,
        lat,
        start,
        guide["windows"][p["window"]],
        p["filter"],
        weekday,
        hour,
        p["tickets"] == "meter",
        first,
    )
    return {
        "street": z[2],
        "side": SIDE.get(z[3], z[3]),
        "cross": z[5:7],
        "post": meter[1] if meter else None,
        "center": [lat, lon],
        "guide": guide,
        "options": {
            k: {"street": v[2], "side": v[3], "geometry": geometry(v)}
            for k, v in picks.items()
        },
        "rules": list(dict.fromkeys(r["label"] for r in rules if r.get("label"))),
        "sweeping": [
            r["fullname"] + " " + r["fromhour"] + "–" + r["tohour"] + "h"
            for r in sweeps
        ],
        "tickets": tickets,
        "coverage": {
            "first_ticket": first,
            "latest_ticket": meta["latest"],
            "partial": True,
        },
        "now": time_label(start),
        "start": start,
        "day": weekday,
        "hour": hour,
        "outlines": [geometry(zones[i]) for (d, _, _), i in near if d <= 260],
        "policy_as_of": z[9],
        "spaces": z[8],
    }
