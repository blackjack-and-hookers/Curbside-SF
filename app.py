import fcntl
import os
import threading
from contextlib import contextmanager
from datetime import date, datetime

import duckdb
import numpy as np
import shapely
from flask import Flask, abort, jsonify, render_template, request
from shapely import Point
from shapely.ops import nearest_points

from citation_archive import catalog, events, view_sql
from citation_stats import LOOKBACKS, MX, MY, project, segment_match, summarize
from holidays_sf import read as holiday_calendar
from parking import SF, SIDE, safe_parking, time_label
from sync import DATA

app = Flask(__name__)
DB = DATA / "parking.duckdb"
guard = threading.Lock()
snapshot = None


def records(result):
    fields = [c[0] for c in result.description]
    return [dict(zip(fields, row)) for row in result.fetchall()]


class MapIndex:
    def __init__(self, db):
        result = db.execute(
            "SELECT curb_zone_id, street, side, cnn, cross1, cross2, geom FROM zones"
        ).fetchall()
        self.zones = [r[:-1] for r in result]
        geo = shapely.from_wkt([r[-1] for r in result])
        self.geos = shapely.transform(geo, lambda xy: xy * [MX, MY])
        self.tree = shapely.STRtree(self.geos)
        result = db.execute("""SELECT post_id,street_name,try_cast(longitude AS DOUBLE) x,
           try_cast(latitude AS DOUBLE) y FROM meters WHERE active_meter_flag='M'
           AND on_offstreet_type='ON' AND x IS NOT NULL AND y IS NOT NULL""").fetchall()
        self.posts = [r[:2] for r in result]
        self.post_points = shapely.points([[r[2] * MX, r[3] * MY] for r in result])
        self.post_tree = shapely.STRtree(self.post_points)
        self.citations = view_sql(db)
        self.types = catalog(db, self.citations)

    def options(self, point):
        home = int(self.tree.nearest(point))
        if point.distance(self.geos[home]) > 35:
            abort(
                422, "No mapped curb within 35 metres. Select a curb in San Francisco."
            )
        _, street, side, cnn, cross1, cross2 = self.zones[home]
        area = self.tree.query(point.buffer(450))
        order = area[np.argsort(shapely.distance(self.geos[area], point))]
        picks = {"here": home}
        opposite = {
            "N": "S",
            "S": "N",
            "E": "W",
            "W": "E",
            "NE": "SW",
            "SW": "NE",
            "NW": "SE",
            "SE": "NW",
        }
        for i in order:
            _, name, face, seg, start, end = self.zones[i]
            if name == street and seg == cnn and face == opposite.get(side):
                picks.setdefault("opposite", int(i))
            for key, cross in (("cross1", cross1), ("cross2", cross2)):
                if (
                    name == cross
                    and street in (start, end)
                    and (key == "cross1" or cross2 != cross1)
                ):
                    picks.setdefault(key, int(i))
        return picks

    def meter(self, i, point):
        ids = self.post_tree.query(self.geos[i].buffer(6))
        for j in sorted(ids, key=lambda j: self.post_points[j].distance(point)):
            p = self.post_points[j]
            if (
                self.posts[j][1] == self.zones[i][1]
                and self.tree.nearest(p) == i
                and p.distance(point) <= 14
            ):
                return self.posts[j][0]
        return None

    def geom(self, i):
        return shapely.geometry.mapping(
            shapely.transform(self.geos[i], lambda xy: xy / [MX, MY])
        )


def number(key, default, low, high, cast=int):
    try:
        value = cast(request.args.get(key, default))
        if low <= value <= high:
            return value
    except (ValueError, TypeError):
        pass
    abort(400, "Invalid " + key)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/garage")
def garage():
    return render_template("garage.html")


@app.errorhandler(400)
@app.errorhandler(422)
@app.errorhandler(503)
def problem(error):
    return jsonify(error=error.description), error.code


@contextmanager
def open_map():
    global snapshot
    # Keep DuckDB's open-file cache and the geometry index on the same
    # revision throughout concurrent requests and snapshot publication.
    with (DATA / "publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        with duckdb.connect(str(DB), read_only=True) as db:
            with guard:
                version = DB.stat().st_ino
                if not snapshot or snapshot[0] != version:
                    snapshot = version, MapIndex(db)
                idx = snapshot[1]
            yield db, idx


@app.get("/api/parking")
def parking():
    lon = number("lon", -122.421, -180, 180, float)
    lat = number("lat", 37.777, -85, 85, float)
    point = Point(lon * MX, lat * MY)
    if not DB.exists():
        abort(
            503,
            "The data import is still running. Try again after the snapshot is ready.",
        )
    with open_map() as (db, idx):
        picks = idx.options(point)
        mode = request.args.get("curb", "here")
        if mode not in picks:
            abort(422, "This side or cross street has no matching mapped curb.")
        i = picks[mode]
        zone, street, side, cnn, _, _ = idx.zones[i]
        snap = nearest_points(point, idx.geos[i])[1]
        x, y = snap.x / MX, snap.y / MY
        post = idx.meter(i, snap)
        meter_rows = (
            records(db.execute("SELECT * FROM meter_policies WHERE postid=?", [post]))
            if post
            else []
        )
        rules = records(
            db.execute(
                "SELECT *, _label AS label, _months AS months FROM policies WHERE curb_zone_id=?",
                [zone],
            )
        )
        sweeps = records(
            db.execute(
                "SELECT * FROM sweeping WHERE cnn=? AND lower(blockside)=lower(?)",
                [cnn, SIDE.get(side, side)],
            )
        )
        now = datetime.now(SF).replace(second=0, microsecond=0)
        start = int(now.timestamp())
        custom = number("custom", 120, 1, 4320)
        expiry = number("paid_until", 0, 0, 4102444800)
        paid = max(0, (expiry - start) // 60)
        parked = number("parked", 0, 0, 10080)
        guide = safe_parking(
            rules,
            sweeps,
            meter_rows,
            bool(post),
            start,
            custom,
            paid,
            parked,
            holiday_calendar(),
        )
        horizon = request.args.get("window", "four")
        filter_mode = request.args.get("filter", "scope")
        if horizon not in guide["windows"] or filter_mode not in {
            "total",
            "day",
            "hour",
            "dayhour",
            "scope",
        }:
            abort(400, "Unknown ticket filter or parking window.")
        day = number("day", now.weekday(), 0, 6)
        hour = number("hour", now.hour, 0, 23)
        covered = records(db.execute("SELECT * FROM coverage"))[0]
        latest = covered["latest_ticket"].date()
        earliest = covered["first_ticket"].date()
        params = request.args.to_dict() | {"day": day, "hour": hour}
        if params.get("history", "all") not in {"all", *(row[0] for row in LOOKBACKS)}:
            abort(400, "Unknown history range.")
        try:
            if params.get("issue_date"):
                date.fromisoformat(params["issue_date"])
            if params.get("month"):
                date.fromisoformat(params["month"] + "-01")
        except ValueError:
            abort(400, "Invalid citation date or month.")
        covered.update(
            first_ticket=earliest.isoformat(), latest_ticket=latest.isoformat()
        )
        nearby = idx.tree.query(snap.buffer(260))

        def block_zone(n):
            geom = idx.geom(n)
            shape = geom["coordinates"]
            paths = [shape] if geom["type"] == "LineString" else shape
            return ("z", *idx.zones[n], paths)

        query = events(db, idx.citations)
        citation_rows = db.execute(
            f"""SELECT * FROM ({query})
            WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ?""",
            [x - 150 / MX, x + 150 / MX, y - 150 / MY, y + 150 / MY],
        ).fetchall()
        tickets = summarize(
            (
                (lon, lat, issue.toordinal(), minute, meter, code)
                for lon, lat, issue, minute, meter, code in citation_rows
            ),
            x,
            y,
            start,
            guide["windows"][horizon],
            params,
            earliest,
            latest,
            segment_match(block_zone(i), (block_zone(n) for n in nearby), project),
        )
        options = {
            key: {
                "street": idx.zones[n][1],
                "side": idx.zones[n][2],
                "geometry": idx.geom(n),
            }
            for key, n in picks.items()
        }
        labels = list(dict.fromkeys(r["label"] for r in rules if r["label"]))
        outlines = [idx.geom(n) for n in nearby]
        return jsonify(
            street=street,
            side=SIDE.get(side, side),
            cross=idx.zones[i][4:6],
            post=post,
            options=options,
            center=[y, x],
            guide=guide,
            rules=labels,
            sweeping=[
                r["fullname"] + " " + r["fromhour"] + "–" + r["tohour"] + "h"
                for r in sweeps
            ],
            tickets=tickets,
            types=idx.types,
            coverage=covered,
            now=time_label(start),
            start=start,
            day=day,
            hour=hour,
            outlines=outlines,
            policy_as_of=date_string(rules[0].get("data_as_of")),
        )


def date_string(value):
    return (value or "")[:10].replace("/", "-")


if __name__ == "__main__":
    import logging

    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8765")), threaded=True)
