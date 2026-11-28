"""Build a consistent local DuckDB snapshot of the complete public exports."""

import csv
import fcntl
import gzip
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.csv as arrow_csv
import requests

from holidays_sf import refresh

DATA = Path(__file__).resolve().parent / "data"
SOURCES = {
    "citations": "ab4h-6ztd",
    "policies": "wntw-x37e",
    "sweeping": "yhqp-riqs",
    "meters": "8vzz-qzz9",
    "meter_policies": "qq7v-hds4",
}


def download(item):
    table, dataset = item
    # Full and recent imports share reference files safely.
    with (DATA / f"{table}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return download_locked(table, dataset)


def download_locked(table, dataset):
    cache = DATA / f"{table}.csv.gz"
    root = f"https://data.sf.gov/api/views/{dataset}"
    for attempt in range(5):
        try:
            meta = requests.get(root, timeout=45)
            meta.raise_for_status()
            revision = str(meta.json()["rowsUpdatedAt"])
            stamp = cache.with_suffix(".revision")
            if cache.exists() and stamp.exists() and stamp.read_text() == revision:
                return table, cache, revision
            with requests.get(
                f"https://data.sf.gov/api/v3/views/{dataset}/export.csv?accessType=DOWNLOAD",
                stream=True,
                timeout=(20, 180),
            ) as r:
                r.raise_for_status()
                with gzip.open(
                    cache.with_suffix(".part"), "wb", compresslevel=1
                ) as out:
                    for chunk in r.iter_content(1024 * 1024):
                        out.write(chunk)
            os.replace(cache.with_suffix(".part"), cache)
            stamp.write_text(revision)
            print(table, "downloaded", flush=True)
            return table, cache, revision
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def sync():
    DATA.mkdir(exist_ok=True)
    with (DATA / "sync.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refresh()
        with ThreadPoolExecutor(max_workers=4) as pool:
            files = list(pool.map(download, SOURCES.items()))
        current = DATA / "parking.duckdb"
        if current.exists():
            with duckdb.connect(str(current), read_only=True) as db:
                partial = db.execute("SELECT partial FROM coverage").fetchone()[0]
                revisions = dict(
                    db.execute("SELECT name,revision FROM sources").fetchall()
                )
            if not partial and all(
                revisions.get(name) == int(rev) for name, _, rev in files
            ):
                print(
                    "The local archive already matches the published revisions.",
                    flush=True,
                )
                return
        build(files)


def import_archive(db, path):
    # Independent batches keep CSV decompression and transaction memory bounded
    # even when the archive grows beyond the size of RAM.
    with gzip.open(path, "rt", newline="") as header_file:
        columns = next(csv.reader(header_file))
    db.execute(
        "CREATE TABLE citations AS SELECT * FROM read_csv(?, header=true, all_varchar=true, normalize_names=true) LIMIT 0",
        [str(path)],
    )
    with arrow_csv.open_csv(
        str(path),
        read_options=arrow_csv.ReadOptions(block_size=32 * 1024 * 1024),
        parse_options=arrow_csv.ParseOptions(newlines_in_values=True),
        convert_options=arrow_csv.ConvertOptions(
            column_types={c: pa.string() for c in columns},
            strings_can_be_null=True,
            null_values=[""],
        ),
    ) as stream:
        for batch in stream:
            db.register("citation_batch", batch)
            db.execute("INSERT INTO citations SELECT * FROM citation_batch")
            db.unregister("citation_batch")


def build(files, partial=False):
    with tempfile.TemporaryDirectory(dir=DATA) as stage:
        target = Path(stage) / "parking.duckdb"
        with duckdb.connect(str(target)) as db:
            db.execute("SET threads=3")
            db.execute("SET memory_limit='3GB'")
            db.execute("SET preserve_insertion_order=false")
            db.execute(
                "CREATE TABLE sources(name VARCHAR, dataset VARCHAR, revision BIGINT, records BIGINT)"
            )
            for table, path, revision in files:
                if table == "citations" and not partial:
                    import_archive(db, path)
                else:
                    db.execute(
                        f"CREATE TABLE {table} AS SELECT * FROM read_csv(?, header=true, all_varchar=true, normalize_names=true, parallel=false)",
                        [path if isinstance(path, list) else str(path)],
                    )
                count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                if not count:
                    raise ValueError(f"Empty source: {table}")
                db.execute(
                    "INSERT INTO sources VALUES (?,?,?,?)",
                    [table, SOURCES[table], revision, count],
                )
                print(table, count, flush=True)
            derive(db, partial)
        # A bootstrap must never replace a completed archive.
        with (DATA / "publish.lock").open("w") as publish:
            fcntl.flock(publish, fcntl.LOCK_EX)
            final = DATA / "parking.duckdb"
            if partial and final.exists():
                return
            os.replace(target, final)


def derive(db, partial):
    desc = "violation_desc" if partial else "violation_description"
    db.execute("CREATE INDEX meter_post ON meter_policies(postid)")
    db.execute("""CREATE TABLE zones AS SELECT curb_zone_id, any_value(shape) AS geom,
        any_value(street_name) AS street, any_value(side_of_street) AS side,
        any_value(street_cnn) AS cnn, any_value(cross_street_start_name) AS cross1,
        any_value(cross_street_end_name) AS cross2 FROM policies
        WHERE shape IS NOT NULL GROUP BY curb_zone_id""")
    db.execute("CREATE INDEX policy_zone ON policies(curb_zone_id)")
    db.execute(f"""CREATE TABLE events AS SELECT lat,lon,t, meter,
        CAST(isodow(t)-1 AS UTINYINT) AS weekday, CAST(hour(t)*60+minute(t) AS USMALLINT) AS minute
        FROM (SELECT try_cast(latitude AS DOUBLE) lat, try_cast(longitude AS DOUBLE) lon,
        regexp_matches(upper({desc}), 'METER|MTR') AS meter,
        coalesce(try_cast(citation_issued_datetime AS TIMESTAMP),
        try_strptime(citation_issued_datetime, ['%Y/%m/%d %I:%M:%S %p','%m/%d/%Y %I:%M:%S %p'])) t FROM citations)
        WHERE lat BETWEEN 37.68 AND 37.85 AND lon BETWEEN -122.54 AND -122.35 AND t IS NOT NULL
        AND t <= (SELECT timezone('America/Los_Angeles',to_timestamp(revision)) FROM sources WHERE name='citations')
        ORDER BY lat,lon""")
    db.execute(
        "CREATE TABLE coverage AS SELECT count(*) mapped, ? as partial, min(t) first_ticket,max(t) latest_ticket FROM events",
        [partial],
    )
    if not db.execute("SELECT mapped FROM coverage").fetchone()[0]:
        raise ValueError("No dated and mappable citations")


if __name__ == "__main__":
    sync()
