"""Count geocoded citation events in a local circle and matched weekly windows."""

from datetime import datetime

import numpy as np

from parking import SF, time_label

MX, MY = 87900, 111000
RADIUS, CELL = 150, 30


def history(db, lon, lat, start, duration, mode, weekday, hour, meter_only, since=None):
    raw = db.execute(
        """SELECT lat,lon,weekday,minute FROM events
      WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND (?=false OR meter)"""
        + (" AND t>=?" if since is not None else ""),
        [
            lat - RADIUS / MY,
            lat + RADIUS / MY,
            lon - RADIUS / MX,
            lon + RADIUS / MX,
            meter_only,
        ]
        + ([since] if since is not None else []),
    ).fetchnumpy()
    dx, dy = (raw["lon"] - lon) * MX, (raw["lat"] - lat) * MY
    nearby = dx * dx + dy * dy <= RADIUS * RADIUS
    dx, dy = dx[nearby], dy[nearby]
    day, minute = raw["weekday"][nearby].astype(int), raw["minute"][nearby].astype(int)
    index = day * 1440 + minute
    # Match historical local weekdays and minutes, including both occurrences
    # of a repeated hour in fall and skipping nonexistent spring-forward times.
    slots = np.zeros(10080, dtype=bool)
    buckets = {}
    for offset in range(duration):
        stamp = start + offset * 60
        d = datetime.fromtimestamp(stamp, SF)
        key = d.weekday() * 1440 + d.hour * 60 + d.minute
        slots[key] = True
        bucket = (d.date(), d.hour)
        values = buckets.setdefault(bucket, [stamp, stamp, set()])
        values[1] = stamp + 60
        values[2].add(key)
    selected = slots[index]
    masks = {
        "total": np.ones(len(day), dtype=bool),
        "day": day == weekday,
        "hour": minute // 60 == hour,
        "dayhour": (day == weekday) & (minute // 60 == hour),
        "scope": selected,
    }
    mask = masks[mode]
    x, y = np.floor(dx[mask] / CELL).astype(int), np.floor(dy[mask] / CELL).astype(int)
    points, counts = np.unique(np.stack([x, y], axis=1), axis=0, return_counts=True)
    cells = [
        [lon + (a + 0.5) * CELL / MX, lat + (b + 0.5) * CELL / MY, int(n)]
        for (a, b), n in zip(points, counts)
    ]
    frequencies = np.bincount(index, minlength=10080)
    bars = [
        {
            "start": time_label(a),
            "end": time_label(b),
            "count": int(frequencies[list(keys)].sum()),
        }
        for a, b, keys in buckets.values()
    ]
    return {
        "cells": cells,
        "count": int(mask.sum()),
        "total": len(day),
        "radius": RADIUS,
        "cell": CELL,
        "bars": bars,
        "matched": int(selected.sum()),
        "peak": max(b["count"] for b in bars),
        "week": np.bincount(day * 24 + minute // 60, minlength=168)
        .reshape(7, 24)
        .tolist(),
        "days": np.bincount(day, minlength=7).tolist(),
        "hours": np.bincount(minute // 60, minlength=24).tolist(),
    }
