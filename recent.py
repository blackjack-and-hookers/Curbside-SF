"""Download a bounded recent snapshot while the full history is being imported."""

import csv
import gzip
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, timedelta

import requests

from sync import DATA


def fetch_week(interval):
    start, stop = interval
    path = DATA / f"week-{start}-{stop}.csv.gz"
    where = (
        f"citation_issued_datetime >= '{start}' and citation_issued_datetime < '{stop}'"
    )
    url = "https://data.sf.gov/resource/ab4h-6ztd.csv"
    query = {"$where": where, "$order": ":id", "$limit": 50000}
    if path.exists():
        return path
    with gzip.open(path.with_suffix(".part"), "wt", newline="") as out:
        writer = csv.writer(out)
        offset = 0
        while True:
            response = requests.get(
                url, params={**query, "$offset": offset}, timeout=180
            )
            response.raise_for_status()
            rows = csv.reader(response.content.decode("utf8").splitlines(keepends=True))
            header = next(rows)
            if not offset:
                writer.writerow(header)
            n = 0
            for row in rows:
                writer.writerow(row)
                n += 1
            if n < 50000:
                break
            offset += n
    path.with_suffix(".part").replace(path)
    return path


def recent():
    end = date.today() + timedelta(days=1)
    start = end - timedelta(days=91)
    intervals = [
        (start + timedelta(days=i), min(start + timedelta(days=i + 7), end))
        for i in range(0, 91, 7)
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(fetch_week, intervals))


def bootstrap():
    """Publish a recent citywide snapshot while the longer full export runs."""
    import fcntl
    from datetime import datetime

    from holidays_sf import refresh
    from sync import SOURCES, build, download

    DATA.mkdir(exist_ok=True)
    with (DATA / "bootstrap.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (DATA / "parking.duckdb").exists():
            return
        refresh()
        weeks = recent()
        files = [
            (
                "citations",
                [str(p) for p in weeks],
                int(datetime.now(UTC).timestamp()),
            )
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            files += list(
                pool.map(
                    download, [(k, v) for k, v in SOURCES.items() if k != "citations"]
                )
            )
        build(files, partial=True)


if __name__ == "__main__":
    bootstrap()
