"""Export losslessly coded citation types and minute/day values by map tile."""

import gzip
from contextlib import ExitStack
from itertools import pairwise

import numpy as np

from citation_archive import catalog, events, view_sql

# Coordinates in millionths of a degree relative to (-123, 37).
PACKED = np.dtype(
    [("x", "<i4"), ("y", "<i4"), ("date", "<u2"), ("minute", "<u2"), ("type", "<u2")]
)


def pack_history(db, dest):
    view = view_sql(db)
    types = catalog(db, view)
    db.execute("CREATE TEMP TABLE violation_codes(code VARCHAR, code_id USMALLINT)")
    db.executemany(
        "INSERT INTO violation_codes VALUES (?,?)",
        [(row[0], i) for i, row in enumerate(types)],
    )
    sql = events(db, view)
    result = db.sql(f"""SELECT
      floor((x+123)*150)::INTEGER tx, floor((y-37)*150)::INTEGER ty,
      round((x+123)*1000000)::INTEGER xi, round((y-37)*1000000)::INTEGER yi,
      date_diff('day',DATE '1900-01-01',issue)::USMALLINT d,
      (minute + CASE WHEN meter THEN 32768 ELSE 0 END)::USMALLINT AS packed_minute,
      code_id
      FROM ({sql}) JOIN violation_codes USING (code)
      ORDER BY tx, ty, xi, yi, d, packed_minute, code_id""").to_arrow_reader(
        batch_size=250_000
    )
    with ExitStack() as stack:
        writers = {}
        count = 0
        for batch in result:
            tx, ty, *values = [col.to_numpy() for col in batch.columns]
            positions = np.r_[
                0, np.flatnonzero((np.diff(tx) != 0) | (np.diff(ty) != 0)) + 1, len(tx)
            ]
            for a, b in pairwise(positions):
                tile = f"h{tx[a]}_{ty[a]}"
                if tile not in writers:
                    writers[tile] = stack.enter_context(
                        gzip.open(dest / f"{tile}.gz", "wb", compresslevel=4)
                    )
                data = np.empty(b - a, dtype=PACKED)
                for field, vector in zip(PACKED.names, values):
                    data[field] = vector[a:b]
                writers[tile].write(data.tobytes())
                count += len(data)
    print(
        f"Packed {count:,} citation events across {len(writers)} history tiles",
        flush=True,
    )
    return [[code, desc, count] for code, desc, count in types]
