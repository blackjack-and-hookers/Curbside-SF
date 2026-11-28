"use strict";
const $ = (id) => document.getElementById(id);
const write = (id, value) => {
  $(id).textContent = value;
};
const names = {
  now: "Now",
  four: "Next 4 hours",
  eight: "Next 8 hours",
  overnight: "Overnight",
  custom: "Custom stay",
};
const verdicts = {
  move: "Move required",
  check: "Check signs",
  pay: "Payment required",
  clear: "Allowed by mapped rules",
};
const days = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];
const fmt = (n) => n.toLocaleString("en-US");
const title = (s) =>
  (s || "").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
days.forEach((d, i) => $("day").add(new Option(d, i)));
for (let h = 0; h < 24; h++)
  $("hour").add(new Option((h % 12 || 12) + (h < 12 ? " AM" : " PM"), h));
const map = L.map("map", { scrollWheelZoom: false }).setView(
  [37.7845298, -122.4209858],
  18,
);
if (window.CurbsideMobile) {
  window.CurbsideMobile.attachMap(map).catch(() =>
    write("status", "Offline street outlines could not be loaded."),
  );
} else
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 20,
    maxNativeZoom: 19,
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  }).addTo(map);
const layer = L.layerGroup().addTo(map);
let point = map.getCenter(),
  windowKey = "four",
  curb = "here",
  custom = 120,
  paidUntil = 0,
  parkedAt = Math.floor(Date.now() / 60000) * 60;
const sessions = new Map();
let editingPayment = false;
let pending,
  last = null,
  recenter = true,
  dayFilter = null,
  hourFilter = null,
  origin = "Example curb";
let locationSequence = 0;
function refreshPaymentFields(now) {
  if (editingPayment) return;
  $("paid").value = Math.max(0, Math.floor((paidUntil - now) / 60));
  $("parked").value = Math.max(0, Math.floor((now - parkedAt) / 60));
}
function restorePayment() {
  const now = Math.floor(Date.now() / 60000) * 60;
  const session = sessions.get(curb);
  paidUntil = session?.paidUntil ?? 0;
  parkedAt = session?.parkedAt ?? now;
  editingPayment = false;
  refreshPaymentFields(now);
}
for (const id of ["paid", "parked"])
  $(id).oninput = () => {
    editingPayment = true;
  };
function selectPoint(lat, lng, source) {
  locationSequence++;
  sessions.clear();
  curb = "here";
  restorePayment();
  point = L.latLng(lat, lng);
  origin = source;
  recenter = true;
  load();
}
map.on("click", (e) =>
  selectPoint(e.latlng.lat, e.latlng.lng, "Selected curb"),
);
$("locate").onclick = () => {
  if (!navigator.geolocation && !window.CurbsideMobile) {
    write(
      "status",
      "Location is unavailable. Tap the map or enter coordinates.",
    );
    return;
  }
  const seq = ++locationSequence;
  write("status", "Finding your location…");
  const getPosition = window.CurbsideMobile
    ? (success, failure) =>
        window.CurbsideMobile.locate().then(success, failure)
    : navigator.geolocation.getCurrentPosition.bind(navigator.geolocation);
  getPosition(
    (pos) => {
      if (seq !== locationSequence) return;
      selectPoint(
        pos.coords.latitude,
        pos.coords.longitude,
        "GPS estimate ±" +
          Math.round(pos.coords.accuracy) +
          " m · confirm the curb",
      );
    },
    () => {
      if (seq === locationSequence)
        write(
          "status",
          "Location is unavailable. Tap the map or enter coordinates.",
        );
    },
    { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
  );
};
$("coords").onsubmit = (e) => {
  e.preventDefault();
  const lat = $("lat").valueAsNumber,
    lon = $("lon").valueAsNumber;
  if (
    !Number.isFinite(lat) ||
    !Number.isFinite(lon) ||
    Math.abs(lat) > 85 ||
    Math.abs(lon) > 180
  ) {
    write("status", "Enter a valid latitude and longitude.");
    return;
  }
  selectPoint(lat, lon, "Entered coordinates");
};
function integer(id, min, max) {
  const val = $(id).valueAsNumber;
  if (Number.isInteger(val) && val >= min && val <= max) return val;
  write("status", "Enter a whole number from " + min + " to " + max + ".");
  $(id).focus();
  return null;
}
$("apply").onclick = () => {
  const paid = integer("paid", 0, 4320),
    elapsed = integer("parked", 0, 10080);
  if (paid === null || elapsed === null) return;
  const now = Math.floor(Date.now() / 60000) * 60;
  paidUntil = now + paid * 60;
  parkedAt = now - elapsed * 60;
  editingPayment = false;
  load();
};
$("custom").onchange = () => {
  const v = integer("custom", 1, 4320);
  if (v !== null) {
    custom = v;
    load();
  }
};
$("curb").onchange = () => {
  sessions.set(curb, { paidUntil, parkedAt });
  curb = $("curb").value;
  restorePayment();
  recenter = true;
  load();
};
$("day").onchange = () => {
  dayFilter = $("day").value;
  load();
};
$("hour").onchange = () => {
  hourFilter = $("hour").value;
  load();
};
$("tickets").onchange = load;
$("historyRange").onchange = load;
$("historyMonth").onchange = () => {
  $("historyDate").value = "";
  load();
};
$("historyDate").onchange = () => {
  $("historyMonth").value = "";
  load();
};
$("clearHistoryDate").onclick = () => {
  $("historyMonth").value = $("historyDate").value = "";
  load();
};
$("citationTrendPanel").addEventListener("toggle", () => {
  const chart = $("citationTrend");
  if ($("citationTrendPanel").open && !chart.dataset.positioned) {
    chart.scrollLeft = chart.scrollWidth;
    chart.dataset.positioned = "yes";
  }
});
$("filter").onchange = () => {
  const mode = $("filter").value;
  $("dayBox").hidden = !["day", "dayhour"].includes(mode);
  $("hourBox").hidden = !["hour", "dayhour"].includes(mode);
  load();
};
for (const [key, name] of Object.entries(names)) {
  const b = document.createElement("button");
  b.type = "button";
  b.dataset.key = key;
  b.append(name, document.createElement("small"));
  b.onclick = () => {
    windowKey = key;
    $("customBox").hidden = key !== "custom";
    load();
  };
  $("windows").append(b);
}
function reset() {
  last = null;
  window.CurbsideReminders?.update(null);
  layer.clearLayers();
  write("street", "Choose a mapped curb");
  write("place", "Tap the map or use the coordinate fields.");
  $("verdict").className = "verdict check";
  write("verdictTitle", "Location unavailable");
  write("verdictText", "");
  write("deadlines", "");
  for (const id of [
    "count",
    "peak",
    "coverage",
    "active",
    "dates",
    "peakInfo",
    "post",
  ])
    write(id, "—");
  for (const id of ["bars", "weekly", "rules", "curb", "riskRows", "citationTrend", "riskContext"]) $(id).replaceChildren();
  for (const b of $("windows").children) b.lastChild.textContent = "—";
}
async function load() {
  if (pending) pending.abort();
  const ctl = new AbortController();
  pending = ctl;
  const now = Math.floor(Date.now() / 1000),
    p = new URLSearchParams({
      lat: point.lat,
      lon: point.lng,
      curb,
      window: windowKey,
      custom,
      paid_until: paidUntil,
      parked: Math.max(0, Math.floor((now - parkedAt) / 60)),
      filter: $("filter").value,
      history: $("historyRange").value,
      tickets: $("tickets").value,
      month: $("historyMonth").value,
      issue_date: $("historyDate").value,
    });
  if (dayFilter !== null) p.set("day", dayFilter);
  if (hourFilter !== null) p.set("hour", hourFilter);
  write("origin", origin);
  write("status", "Checking this curb…");
  document.querySelector("main").setAttribute("aria-busy", "true");
  try {
    let d;
    if (window.CurbsideMobile)
      d = await window.CurbsideMobile.lookup(Object.fromEntries(p));
    else {
      const r = await fetch("/api/parking?" + p, { signal: ctl.signal });
      d = await r.json();
      if (!r.ok) throw Error(d.error || "Could not load this curb.");
    }
    if (ctl === pending) {
      render(d);
      last = d;
      write("status", "");
    }
  } catch (e) {
    if (ctl === pending && e.name !== "AbortError") {
      reset();
      write("status", e.message);
    }
  } finally {
    if (ctl === pending)
      document.querySelector("main").setAttribute("aria-busy", "false");
  }
}
function drawMap(d) {
  layer.clearLayers();
  L.geoJSON(d.outlines, {
    style: { color: "#8ca8a5", weight: 1.4, opacity: 0.85 },
    interactive: false,
  }).addTo(layer);
  const max = Math.max(1, ...d.tickets.cells.map((c) => c[2]));
  for (const [x, y, n] of d.tickets.cells) {
    const shade = Math.sqrt(n / max),
      colors = ["#ffdf98", "#f7b36e", "#e38c51", "#c6604a", "#973750"];
    const b = L.rectangle(
      [
        [y - 15 / 111000, x - 15 / 87900],
        [y + 15 / 111000, x + 15 / 87900],
      ],
      {
        weight: 0.4,
        color: "#805849",
        fillColor: colors[Math.min(4, Math.floor(shade * 5))],
        fillOpacity: 0.64,
        bubblingMouseEvents: true,
      },
    );
    b.bindTooltip(fmt(n) + " recorded ticket" + (n === 1 ? "" : "s"));
    b.addTo(layer);
  }
  for (const [key, choice] of Object.entries(d.options)) {
    L.geoJSON(choice.geometry, {
      style: {
        color: key === curb ? "#006d70" : "#517083",
        weight: key === curb ? 7 : 3,
      },
      interactive: false,
    }).addTo(layer);
  }
  L.circleMarker(d.center, {
    radius: 6,
    color: "white",
    weight: 2,
    fillColor: "#006d70",
    fillOpacity: 1,
    interactive: false,
  }).addTo(layer);
  if (recenter) {
    map.setView(d.center, 18);
    recenter = false;
  }
}
function render(d) {
  refreshPaymentFields(d.start);
  window.CurbsideReminders?.update(d);
  const g = d.guide,
    t = d.tickets,
    v = g.verdicts[windowKey],
    minutes = g.windows[windowKey],
    deadlines = g.deadlines;
  if (d.types && $("tickets").options.length !== d.types.length + 2) {
    const selected = $("tickets").value;
    $("tickets").replaceChildren(
      new Option("All citations", "all"),
      new Option("Meter-related citations", "meter"),
      ...d.types.map(([code, desc]) => new Option(
        code ? (desc ? desc + " · " + code : code) : "No published violation code", "type:" + code
      )),
    );
    $("tickets").value = selected;
  }
  write("street", title(d.street));
  write(
    "place",
    d.side + " side · " + d.cross.filter(Boolean).map(title).join(" to "),
  );
  $("lat").value = point.lat.toFixed(6);
  $("lon").value = point.lng.toFixed(6);
  $("curb").replaceChildren(
    ...Object.entries(d.options).map(
      ([key, c]) =>
        new Option(
          {
            here: "This side",
            opposite: "Opposite side",
            cross1: "Cross street",
            cross2: "Cross street",
          }[key] +
            " · " +
            title(c.street) +
            " (" +
            c.side +
            ")",
          key,
        ),
    ),
  );
  $("curb").value = curb;
  $("day").value = d.day;
  $("hour").value = d.hour;
  const first = d.coverage.first_ticket;
  const last = d.coverage.latest_ticket;
  $("historyDate").min = first;
  $("historyDate").max = last;
  $("historyMonth").min = first.slice(0, 7);
  $("historyMonth").max = last.slice(0, 7);
  write("selectedTime", names[windowKey] + " · " + d.now + " SF");
  $("verdict").className = "verdict " + v;
  const span =
    minutes === 1
      ? "this minute"
      : minutes % 60 === 0
        ? minutes / 60 + " hours"
        : minutes + " minutes";
  write(
    "verdictTitle",
    v === "clear"
      ? "Parking allowed for " + span
      : v === "move"
        ? deadlines.move.in === 0
          ? "Move your car now"
          : "Move before " + deadlines.move.time
        : v === "pay"
          ? deadlines.pay.in === 0
            ? "Pay the meter now"
            : "Pay by " + deadlines.pay.time
          : "Check the posted sign",
  );
  write(
    "verdictText",
    v === "clear"
      ? "The mapped schedule covers your selected stay. Confirm the signs at your space."
      : v === "move"
        ? deadlines.move.reason
        : v === "pay"
          ? "Your entered payment does not cover the whole metered period."
          : "The published schedules do not confirm the whole stay for this car.",
  );
  const events = [];
  if (v === "move" && deadlines.check && deadlines.check.in < deadlines.move.in)
    events.push(
      "Confirm posted rules " +
        (deadlines.check.in === 0 ? "now" : "by " + deadlines.check.time) +
        ".",
    );
  if (deadlines.move && v !== "move")
    events.push(
      "Move " +
        (deadlines.move.in === 0 ? "now" : "before " + deadlines.move.time) +
        " · " +
        deadlines.move.reason,
    );
  if (deadlines.pay && v !== "pay" && deadlines.pay.in < minutes)
    events.push(
      "Payment required " +
        (deadlines.pay.in === 0 ? "now" : "by " + deadlines.pay.time),
    );
  if (
    v === "move" &&
    deadlines.move.in > 0 &&
    (!deadlines.check || deadlines.check.in >= deadlines.move.in) &&
    (!deadlines.pay || deadlines.pay.in >= deadlines.move.in)
  ) {
    events.unshift(
      "Mapped rules allow " + deadlines.move.in + " minutes from now.",
    );
  }
  for (const h of g.holidays.filter((h) => h.offset < minutes))
    events.push(
      h.name +
        " · meters " +
        h.meters.toLowerCase() +
        ", nightly sweeping " +
        h.night.toLowerCase() +
        ".",
    );
  write("deadlines", events.join(" / "));
  for (const b of $("windows").children) {
    const k = b.dataset.key;
    b.setAttribute("aria-pressed", k === windowKey);
    b.lastChild.textContent = verdicts[g.verdicts[k]];
  }
  write(
    "post",
    d.post
      ? "Matched meter " + d.post + ". Enter the time remaining on its display."
      : "Enter any payment shown at your space. Confirm the meter number and hours on site.",
  );
  write(
    "active",
    g.active.length
      ? "In effect now · " + g.active.join(" / ")
      : "Active rules are missing for this time.",
  );
  $("rules").replaceChildren(
    ...[...d.rules, ...d.sweeping].map((s) => {
      const li = document.createElement("li");
      li.textContent = s;
      return li;
    }),
  );
  write(
    "dates",
    "Curb policies as of " +
      d.policy_as_of +
      ". Overnight runs to the next 8 AM in San Francisco. Now checks the current minute.",
  );
  write(
    "coverage",
    d.coverage.first_ticket +
      " — " +
      d.coverage.latest_ticket +
      (d.coverage.partial ? " · recent import" : " · full import"),
  );
  write("count", fmt(t.count));
  const peaks = t.bars.filter((b) => b.count === t.peak);
  write(
    "peak",
    !t.peak
      ? "No matching tickets"
      : peaks[0].start + " – " + peaks[0].end.replace(/^\w+ /, ""),
  );
  write(
    "peakInfo",
    t.peak
      ? fmt(t.peak) +
          " of " +
          fmt(t.matched) +
          " matched tickets in this interval" +
          (peaks.length > 1 ? " · " + peaks.length + " intervals tied" : "") +
          ". " +
          (t.matched < 10 ? "Sparse history. " : "") +
          "Includes only the portion of each hour inside your window."
      : "No peak can be identified in the selected window.",
  );
  $("bars").replaceChildren(
    ...t.bars.map((b) => {
      const div = document.createElement("div");
      div.className = "barrow";
      const lbl = document.createElement("span"),
        bar = document.createElement("i"),
        n = document.createElement("span");
      lbl.textContent = b.start + " – " + b.end.replace(/^\w+ /, "");
      n.textContent = fmt(b.count);
      bar.style.width = (t.peak ? (100 * b.count) / t.peak : 0) + "%";
      div.append(lbl, bar, n);
      return div;
    }),
  );
  drawWeek(t);
  drawCitationTrend(t.trend);
  drawRisk(t.risk, windowKey);
  drawMap(d);
}

const riskLabels = {
  30: "30 days", 90: "90 days", "6m": "6 months", 365: "1 year",
  "3y": "3 years", "5y": "5 years", "10y": "10 years",
};
function drawRisk(rows, windowKey) {
  const mode = $("filter").value;
  const day = days[$("day").value];
  const hour = $("hour").selectedOptions[0]?.textContent;
  const scope = {
    scope: "Same weekday and clock times as " + names[windowKey].toLowerCase(),
    total: "Same weekday and clock times as " + names[windowKey].toLowerCase(),
    day: "Every recorded hour on " + day + "s",
    hour: "The hour beginning at " + hour + " each day",
    dayhour: day + "s during the hour beginning at " + hour,
  }[mode];
  write("riskContext", rows.length
    ? scope + ". Compared through the last full date of published data."
    : "This curb has no mapped street segment for a block estimate.");
  const table = document.createElement("table");
  const header = table.createTHead().insertRow();
  for (const label of ["Lookback", "Windows with a citation", "Frequency"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const row of rows) {
    const line = body.insertRow();
    line.insertCell().textContent = riskLabels[row.window];
    line.insertCell().textContent = fmt(row.hits) + " / " + fmt(row.sessions) +
      (row.partial ? " · partial history" : "");
    line.insertCell().textContent = row.percent === null ? "—" : row.percent + "%";
  }
  $("riskRows").replaceChildren(...(rows.length ? [table] : []));
}
function drawCitationTrend(trend) {
  const el = $("citationTrend");
  const max = Math.max(1, ...trend.map(([, count]) => count));
  const view = el.scrollLeft;
  el.replaceChildren(...trend.map(([month, count]) => {
    const btn = document.createElement("button");
    const bar = document.createElement("i");
    btn.type = "button";
    btn.title = month + " · " + fmt(count) + " citations";
    btn.setAttribute("aria-label", btn.title);
    btn.setAttribute("aria-pressed", String($("historyMonth").value === month));
    bar.style.height = (4 + 76 * count / max) + "px";
    btn.append(bar, month.endsWith("-01") ? month.slice(0, 4) : month.slice(5));
    btn.onclick = () => {
      $("historyMonth").value = month;
      $("historyDate").value = "";
      load();
    };
    return btn;
  }));
  el.scrollLeft = view;
}
load();
setInterval(() => {
  if (!document.hidden && last) load();
}, 60000);

function drawWeek(t) {
  const table = document.createElement("table");
  table.setAttribute(
    "aria-label",
    "Historic ticket counts by San Francisco weekday and hour",
  );
  const headings = [
    "Day",
    ...Array.from({ length: 24 }, (_, h) => String(h).padStart(2, "0")),
    "Total",
  ];
  const header = table.createTHead().insertRow();
  for (const heading of headings) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = heading;
    header.append(th);
  }
  const body = table.createTBody(),
    max = Math.max(1, ...t.week.flat());
  for (let day = 0; day < 7; day++) {
    const row = body.insertRow(),
      th = document.createElement("th");
    th.scope = "row";
    th.textContent = days[day].slice(0, 3);
    row.append(th);
    t.week[day].forEach((n, h) => {
      const cell = row.insertCell(),
        b = document.createElement("button");
      b.textContent = fmt(n);
      b.style.backgroundColor =
        "rgba(220,118,60," + (0.05 + 0.55 * Math.sqrt(n / max)) + ")";
      b.setAttribute(
        "aria-label",
        days[day] + " " + h + ":00, " + fmt(n) + " tickets. Show on map",
      );
      b.onclick = () => {
        dayFilter = day;
        hourFilter = h;
        $("filter").value = "dayhour";
        $("dayBox").hidden = false;
        $("hourBox").hidden = false;
        load();
      };
      cell.append(b);
    });
    row.insertCell().textContent = fmt(t.days[day]);
  }
  const footer = table.createTFoot().insertRow();
  for (const val of ["Total", ...t.hours.map(fmt), fmt(t.total)])
    footer.insertCell().textContent = val;
  $("weekly").replaceChildren(table);
}

window.addEventListener("offline-data-updated", load);
