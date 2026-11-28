"""Normalize the quoted DataSF export and the SODA bootstrap schema."""

STAMP = """coalesce(try_cast(citation_issued_datetime AS TIMESTAMP),
    try_strptime(citation_issued_datetime, ['%Y/%m/%d %I:%M:%S %p','%m/%d/%Y %I:%M:%S %p']))"""
EPOCH = 693596  # date(1900, 1, 1).toordinal()


def view_sql(db):
    columns = {row[0] for row in db.sql("describe citations").fetchall()}
    description = (
        "violation_description"
        if "violation_description" in columns
        else "violation_desc"
    )
    return f"""SELECT {STAMP} AS t, try_cast(longitude AS DOUBLE) AS x,
       try_cast(latitude AS DOUBLE) AS y, coalesce(trim(violation), '') AS code,
       coalesce(trim({description}), '') AS description,
       nullif(regexp_replace(upper(trim(citation_location)), '\\s+', ' ', 'g'), '') AS address,
       coalesce(regexp_matches(upper({description}), 'METER|MTR'), false) AS meter
       FROM citations"""


def catalog(db, view):
    return db.sql(f"""SELECT code, first(description ORDER BY n DESC, description) description, sum(n) n
        FROM (SELECT code, description, count(*) n FROM ({view}) GROUP BY ALL)
        GROUP BY code ORDER BY n DESC, code""").fetchall()


def events(db, view):
    return f"""SELECT x,y,t::DATE AS issue, (hour(t)*60+minute(t))::USMALLINT AS minute,
       meter, code FROM ({view}) WHERE x BETWEEN -122.54 AND -122.35
       AND y BETWEEN 37.68 AND 37.85
       AND t <= (SELECT timezone('America/Los_Angeles',to_timestamp(revision)) FROM sources WHERE name='citations')"""
