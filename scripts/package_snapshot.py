"""Write a fresh public archive from the local full DataSF import."""

import os
import subprocess
import tempfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/parking.duckdb"
DEST = ROOT / "snapshots/parking.duckdb.zst"
# Preserve the published DataSF citation fields without implicitly adding new ones.
CITATIONS = """citation_number, citation_issued_datetime, violation, violation_description,
    citation_location, vehicle_plate_state, vehicle_plate, fine_amount, date_added, the_geom,
    supervisor_district, analysis_neighborhood, latitude, longitude, data_as_of, data_loaded_at"""
PROJECTIONS = {
    "citations": CITATIONS,
    "policies": "* EXCLUDE (created_user, last_edited_user)",
    "meters": "* EXCLUDE (_comments, nfc_key)",
    "sweeping": "*",
    "meter_policies": "*",
    "zones": "*",
    "events": "*",
    "sources": "*",
    "coverage": "*",
}


def package():
    DEST.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DEST.parent) as temp:
        work = Path(temp)
        dbfile = work / "parking.duckdb"
        with duckdb.connect(str(dbfile)) as db:
            db.execute("SET threads=2")
            db.execute("SET memory_limit='2GB'")
            # ATTACH requires a string literal.
            source = str(SOURCE).replace("'", "''")
            db.execute(f"ATTACH '{source}' AS src (READ_ONLY)")
            if db.sql("SELECT partial FROM src.coverage").fetchone()[0]:
                raise ValueError("A full archive is required for publication")
            for table, columns in PROJECTIONS.items():
                db.execute(f"CREATE TABLE {table} AS SELECT {columns} FROM src.{table}")
                diff = db.sql(f"SELECT (SELECT count(*) FROM {table}) - (SELECT count(*) FROM src.{table})").fetchone()[0]
                if diff:
                    raise ValueError(f"Row count changed for {table}")
            db.execute("CREATE INDEX policy_zone ON policies(curb_zone_id)")
            db.execute("CREATE INDEX meter_post ON meter_policies(postid)")
        archive = work / DEST.name
        subprocess.run(["zstd", "-q", "-T2", "-5", str(dbfile), "-o", str(archive)], check=True)
        subprocess.run(["zstd", "-qt", str(archive)], check=True)
        os.replace(archive, DEST)


if __name__ == "__main__":
    package()
