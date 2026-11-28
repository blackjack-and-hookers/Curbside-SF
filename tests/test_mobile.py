"""Compare a packaged offline location with the source database."""

import base64
import gzip
import json
from datetime import datetime

import duckdb
import pytest

from history import history
from mobile.export import grid
from mobile.src.offline import lookup
from parking import SF
from sync import DATA


@pytest.mark.skipif(
    not (DATA / "mobile/manifest.json").exists(), reason="requires packaged city data"
)
def test_offline_meter_counts_match_database():
    lat, lon = 37.7845298, -122.4209858
    meta = json.loads((DATA / "mobile/manifest.json").read_text())
    root = DATA / "mobile" / meta["version"]
    x, y = grid(lon, lat)
    if meta["schema"] < 5:
        pytest.skip("requires the full history pack")
    rows = []
    archives = []
    for i in range(x - 1, x + 2):
        for j in range(y - 1, y + 2):
            path = root / f"{i}_{j}.gz"
            history_path = root / f"h{i}_{j}.gz"
            if history_path.exists():
                archives.append(base64.b64encode(history_path.read_bytes()).decode())
            if path.exists():
                with gzip.open(path, "rt") as f:
                    rows.extend(json.loads(line) for line in f)
    start = int(datetime(2026, 11, 17, 9, 30, tzinfo=SF).timestamp())
    params = {
        "lon": lon,
        "lat": lat,
        "custom": 120,
        "paid_until": 0,
        "parked": 0,
        "start": start,
        "tickets": "meter",
        "window": "four",
        "filter": "total",
    }
    result = lookup(rows, meta, params, archives)
    assert result["post"] and set(result["options"]) == {
        "here",
        "opposite",
        "cross1",
        "cross2",
    }
    cy, cx = result["center"]
    with duckdb.connect(str(DATA / "parking.duckdb"), read_only=True) as db:
        reference = history(db, cx, cy, start, 240, "total", 1, 9, True, meta["first"])
    assert result["tickets"]["week"] == reference["week"]
    assert result["tickets"]["matched"] == reference["matched"]
    assert result["guide"]["deadlines"]["pay"]["in"] == 0
