"""Offline map query used by both native clients, in a local Python worker."""

import base64
import gzip
import math
import struct
from datetime import date, datetime

from citation_stats import RADIUS, project, segment_match, summarize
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


def geometry(zone):
    return {"type": "MultiLineString", "coordinates": zone[7]}


def packed_events(archives, types, center, live_first=None):
    x = round((center[0] + 123) * 1_000_000)
    y = round((center[1] - 37) * 1_000_000)
    dx = math.ceil(RADIUS / MX * 1_000_000) + 1
    dy = math.ceil(RADIUS / MY * 1_000_000) + 1
    for archive in archives:
        data = gzip.decompress(base64.b64decode(archive))
        for lon, lat, issue, minutes, code_id in struct.iter_unpack("<iiHHH", data):
            ordinal = issue + 693596
            if abs(lon - x) > dx or abs(lat - y) > dy:
                continue
            if live_first is None or ordinal < live_first:
                yield (
                    lon / 1000000 - 123,
                    lat / 1000000 + 37,
                    ordinal,
                    minutes & 32767,
                    minutes & 32768,
                    types[code_id][0],
                )


def ticket_events(rows, archives, meta, center):
    live_first = meta.get("liveFirst")
    ordinal = date.fromisoformat(live_first).toordinal() if live_first else None
    yield from packed_events(archives, meta["types"], center, ordinal)
    for _, lon, lat, issue, minute, meter, *code in (r for r in rows if r[0] == "t"):
        yield (
            lon,
            lat,
            date.fromisoformat(issue).toordinal(),
            minute,
            meter,
            code[0] if code else "",
        )


def lookup(rows, meta, p, archives=()):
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
    first = date.fromisoformat(meta["first"])
    latest = date.fromisoformat(meta["latest"])
    tickets = summarize(
        ticket_events(rows, archives, meta, (lon, lat)),
        lon,
        lat,
        start,
        guide["windows"][p["window"]],
        p,
        first,
        latest,
        segment_match(z, (zones[i] for (d, _, _), i in near if d <= 260), project),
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
        "types": meta["types"],
        "coverage": {
            "first_ticket": first.isoformat(),
            "latest_ticket": meta["latest"],
            "partial": meta["partial"],
        },
        "now": time_label(start),
        "start": start,
        "day": weekday,
        "hour": hour,
        "outlines": [geometry(zones[i]) for (d, _, _), i in near if d <= 260],
        "policy_as_of": z[9],
        "spaces": z[8],
    }
