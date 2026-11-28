"""Create the mobile offline bundle from the published DuckDB snapshot."""

import gzip
import hashlib
import itertools
import json
import math
import os
import shutil
import sys
import tempfile
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path

import duckdb
from shapely import from_wkt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from holidays_sf import read
from sync import DATA

RULE = [
    "start_date",
    "end_date",
    "days_of_week",
    "weeks_of_month",
    "time_of_day_start",
    "time_of_day_end",
    "policy_category",
    "activity",
    "vehicle_type",
    "designated_period",
    "designated_period_except",
    "days_of_month",
    "months",
    "max_stay",
    "max_stay_unit",
    "label",
    "paid_parking_flag",
]
METER = [
    "dayofweek",
    "startdate",
    "enddate",
    "starttime",
    "endtime",
    "scheduletype",
    "timelimitminutes",
]
SWEEP = [
    "weekday",
    "week1",
    "week2",
    "week3",
    "week4",
    "week5",
    "fromhour",
    "tohour",
    "fullname",
]


def grid(lon, lat):
    return math.floor((lon + 123) * 150), math.floor((lat - 37) * 150)


def batches(cur):
    while rows := cur.fetchmany(10000):
        yield from rows


def parts(wkt):
    g = from_wkt(wkt)
    return [
        [[round(x, 6), round(y, 6)] for x, y in line.coords]
        for line in (g.geoms if g.geom_type == "MultiLineString" else [g])
    ]


def compact(val):
    return json.dumps(val, ensure_ascii=False, separators=(",", ":"))


def export():
    dest = DATA / "mobile"
    dest.mkdir(exist_ok=True)
    with (
        duckdb.connect(str(DATA / "parking.duckdb"), read_only=True) as db,
        tempfile.TemporaryDirectory(dir=dest) as stage,
    ):
        stage = Path(stage)
        latest = db.execute("SELECT latest_ticket FROM coverage").fetchone()[0].date()
        first = max(
            latest - timedelta(days=89),
            db.execute("SELECT first_ticket FROM coverage").fetchone()[0].date(),
        )
        revisions = db.execute(
            "SELECT name,revision FROM sources ORDER BY name"
        ).fetchall()
        version = hashlib.sha256(
            compact(
                [4, revisions, first.isoformat(), latest.isoformat(), read()]
            ).encode()
        ).hexdigest()[:18]
        package = dest / version
        if not package.exists():
            packs = stage / "packs"
            packs.mkdir()
            streams = {}

            def write(key, entry):
                if key not in streams:
                    streams[key] = stack.enter_context(
                        gzip.open(packs / (key + ".gz"), "wt", compresslevel=5)  # noqa: SIM115 - owned by ExitStack
                    )
                streams[key].write(compact(entry) + "\n")

            sweeps = {}
            atlas = {}
            for cnn, side, street, line, *row in batches(
                db.execute(
                    "SELECT cnn,blockside,corridor,line,"
                    + ",".join(SWEEP)
                    + " FROM sweeping"
                )
            ):
                if cnn and side:
                    sweeps.setdefault((cnn, side.lower()), []).append(row)
                if line and cnn not in atlas:
                    atlas[cnn] = [street, parts(line)]
            from parking import SIDE

            with ExitStack() as stack:
                columns = [
                    "_" + col if col in ("months", "label") else col for col in RULE
                ]
                query = (
                    "SELECT curb_zone_id,street_name,side_of_street,street_cnn,cross_street_start_name,cross_street_end_name,shape,num_spaces,data_as_of,"
                    + ",".join(columns)
                    + " FROM policies WHERE shape IS NOT NULL ORDER BY curb_zone_id"
                )
                for zid, rows in itertools.groupby(
                    batches(db.execute(query)), key=lambda r: r[0]
                ):
                    rows = list(rows)
                    _, street, side, cnn, a, b, line, spaces, asof, *_ = rows[0]
                    geom = parts(line)
                    points = [xy for path in geom for xy in path]
                    if not points:
                        continue
                    zone = [
                        "z",
                        zid,
                        street,
                        side,
                        cnn,
                        a,
                        b,
                        geom,
                        spaces,
                        (asof or "")[:10].replace("/", "-"),
                        [r[9:] for r in rows],
                        sweeps.get((cnn, SIDE.get(side, side or "").lower()), []),
                    ]
                    keys = {grid(*p) for p in points}
                    for x in range(
                        min(k[0] for k in keys), max(k[0] for k in keys) + 1
                    ):
                        for y in range(
                            min(k[1] for k in keys), max(k[1] for k in keys) + 1
                        ):
                            write(f"{x}_{y}", zone)
                print("Mobile curb schedules packed", flush=True)
                q = (
                    "SELECT m.post_id,m.street_name,try_cast(m.longitude AS DOUBLE) x,try_cast(m.latitude AS DOUBLE) y,"
                    + ",".join("p." + k for k in METER)
                    + " FROM meters m LEFT JOIN meter_policies p ON m.post_id=p.postid WHERE active_meter_flag='M' AND on_offstreet_type='ON' AND x IS NOT NULL AND y IS NOT NULL ORDER BY post_id"
                )
                for post, rows in itertools.groupby(
                    batches(db.execute(q)), key=lambda r: r[0]
                ):
                    rows = list(rows)
                    _, street, lon, lat, *_ = rows[0]
                    x, y = grid(lon, lat)
                    write(
                        f"{x}_{y}",
                        ["m", post, street, lon, lat, [r[4:] for r in rows if r[4]]],
                    )
                for lon, lat, day, minute, meter in batches(
                    db.execute(
                        "SELECT lon,lat,cast(t AS DATE),minute,meter FROM events WHERE t>=?",
                        [first],
                    )
                ):
                    x, y = grid(lon, lat)
                    write(
                        f"{x}_{y}",
                        [
                            "t",
                            round(lon, 6),
                            round(lat, 6),
                            day.isoformat(),
                            minute,
                            int(bool(meter)),
                        ],
                    )
            with gzip.open(packs / "streets.gz", "wt", compresslevel=6) as f:
                f.write(compact(list(atlas.values())))
            info = {
                "schema": 4,
                "version": version,
                "first": first.isoformat(),
                "latest": latest.isoformat(),
                "ruleFields": RULE,
                "meterFields": METER,
                "sweepFields": SWEEP,
                "holidays": read(),
                "files": {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(packs.glob("*.gz"))
                },
            }
            (packs / "manifest.json").write_text(compact(info))
            os.replace(packs, package)
        temp = stage / "manifest.json"
        shutil.copyfile(package / "manifest.json", temp)
        os.replace(temp, dest / "manifest.json")
        print(package, flush=True)


if __name__ == "__main__":
    export()
