// Refresh a neighbourhood directly from DataSF. Only selected public fields
// are requested; the private garage never participates in an update.
const ROOT = "https://data.sf.gov/resource/";
const DAYS_MS = 86400000;
async function rows(id, select, where, order = ":id") {
  const all = [];
  for (let offset = 0; ; offset += 5000) {
    const q = new URLSearchParams({
      $select: select,
      $where: where,
      $order: order,
      $limit: 5000,
      $offset: offset,
    });
    const r = await fetch(ROOT + id + ".json?" + q, {
      signal: AbortSignal.timeout(90000),
    });
    if (!r.ok)
      throw Error(
        "DataSF returned " +
          r.status +
          ". Your previous offline data is still available.",
      );
    const page = await r.json();
    all.push(...page);
    if (page.length < 5000) return all;
  }
}
function listFilter(values) {
  return values
    .map((s) => "'" + String(s).replaceAll("'", "''") + "'")
    .join(",");
}
async function byIDs(id, fields, key, values) {
  const data = [];
  for (let i = 0; i < values.length; i += 70) {
    data.push(
      ...(await rows(
        id,
        fields,
        key + " in (" + listFilter(values.slice(i, i + 70)) + ")",
      )),
    );
  }
  return data;
}
function groups(items, key) {
  const result = new Map();
  for (const r of items) {
    if (!result.has(r[key])) result.set(r[key], []);
    result.get(r[key]).push(r);
  }
  return result;
}
function cols(fields, row) {
  return fields.map((k) => (row[k] == null ? null : String(row[k])));
}
export async function capture(lat, lon, manifest, status) {
  // Anchor the rolling range to the latest plausible issue date in the
  // published feed. A few historical records contain future issue dates.
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Los_Angeles",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const next = new Date(Date.parse(today + "T00:00Z") + DAYS_MS)
    .toISOString()
    .slice(0, 10);
  const latestRows = await rows(
    "ab4h-6ztd",
    "max(citation_issued_datetime) AS latest",
    "citation_issued_datetime < '" + next + "'",
    "latest",
  );
  if (!latestRows[0]?.latest)
    throw Error("DataSF did not return a citation coverage date.");
  const latest = latestRows[0].latest.slice(0, 10);
  const first = new Date(Date.parse(latest + "T00:00Z") - 89 * DAYS_MS)
    .toISOString()
    .slice(0, 10);
  const w = (lon - 760 / 87900).toFixed(6),
    e = (lon + 760 / 87900).toFixed(6),
    s = (lat - 760 / 111000).toFixed(6),
    n = (lat + 760 / 111000).toFixed(6);
  const box =
    "intersects(shape, 'POLYGON((" +
    w +
    " " +
    s +
    "," +
    e +
    " " +
    s +
    "," +
    e +
    " " +
    n +
    "," +
    w +
    " " +
    n +
    "," +
    w +
    " " +
    s +
    "))')";
  status("Downloading curb rules and recent citations…");
  const [rules, posts, tickets] = await Promise.all([
    rows(
      "wntw-x37e",
      [
        "curb_zone_id",
        "street_name",
        "side_of_street",
        "street_cnn",
        "cross_street_start_name",
        "cross_street_end_name",
        "shape",
        "num_spaces",
        "data_as_of",
        ...manifest.ruleFields,
      ].join(","),
      box,
    ),
    rows(
      "8vzz-qzz9",
      "post_id,street_name,latitude,longitude",
      "active_meter_flag='M' AND on_offstreet_type='ON' AND within_box(shape," +
        [n, w, s, e].join(",") +
        ")",
    ),
    rows(
      "ab4h-6ztd",
      "citation_issued_datetime,latitude,longitude,violation,violation_desc",
      "citation_issued_datetime >= '" +
        first +
        "' AND citation_issued_datetime < '" +
        next +
        "' AND latitude between " +
        s +
        " and " +
        n +
        " AND longitude between " +
        w +
        " and " +
        e,
    ),
  ]);
  if (!rules.length)
    throw Error("DataSF returned no curb policies for this area.");
  status("Downloading meter and sweeping schedules…");
  const [sweeps, schedules] = await Promise.all([
    byIDs(
      "yhqp-riqs",
      ["cnn", "blockside", ...manifest.sweepFields].join(","),
      "cnn",
      [...new Set(rules.map((r) => r.street_cnn).filter(Boolean))],
    ),
    byIDs(
      "qq7v-hds4",
      ["postid", ...manifest.meterFields].join(","),
      "postid",
      [...new Set(posts.map((p) => p.post_id))],
    ),
  ]);
  const byCNN = groups(sweeps, "cnn"),
    byPost = groups(schedules, "postid");
  const sides = {
    N: "north",
    S: "south",
    E: "east",
    W: "west",
    NE: "northeast",
    NW: "northwest",
    SE: "southeast",
    SW: "southwest",
  };
  const records = [];
  for (const [id, policies] of groups(rules, "curb_zone_id")) {
    const r = policies[0],
      g = r.shape;
    if (!g || !["LineString", "MultiLineString"].includes(g.type)) continue;
    records.push([
      "z",
      id,
      r.street_name,
      r.side_of_street,
      r.street_cnn,
      r.cross_street_start_name,
      r.cross_street_end_name,
      g.type === "LineString" ? [g.coordinates] : g.coordinates,
      r.num_spaces,
      (r.data_as_of || "").slice(0, 10),
      policies.map((k) => cols(manifest.ruleFields, k)),
      (byCNN.get(r.street_cnn) || [])
        .filter((v) => v.blockside?.toLowerCase() === sides[r.side_of_street])
        .map((k) => cols(manifest.sweepFields, k)),
    ]);
  }
  for (const p of posts)
    records.push([
      "m",
      p.post_id,
      p.street_name,
      +p.longitude,
      +p.latitude,
      (byPost.get(p.post_id) || []).map((k) => cols(manifest.meterFields, k)),
    ]);
  const codes = new Map();
  for (const t of tickets) {
    const issue = t.citation_issued_datetime;
    const code = (t.violation || "").trim();
    if (!codes.has(code)) codes.set(code, [code, (t.violation_desc || "").trim(), 0]);
    codes.get(code)[2]++;
    records.push([
      "t",
      +t.longitude,
      +t.latitude,
      issue.slice(0, 10),
      +issue.slice(11, 13) * 60 + +issue.slice(14, 16),
      /METER|MTR/i.test(t.violation_desc || "") ? 1 : 0,
      code,
    ]);
  }
  return {
    schema: manifest.schema,
    lat,
    lon,
    first,
    latest,
    types: [...codes.values()],
    records,
    downloaded: new Date().toISOString(),
  };
}
