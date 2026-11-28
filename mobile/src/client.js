import { gunzipSync, strFromU8 } from "fflate";
import { Capacitor } from "@capacitor/core";
import { Geolocation } from "@capacitor/geolocation";
import { Clipboard } from "@capacitor/clipboard";
import { Browser } from "@capacitor/browser";
import { capture } from "./update";

const manifest = fetch("packs/manifest.json").then((r) => r.json());
const cache = new Map();
const $ = (id) => document.getElementById(id);
function decode(bytes) {
  return strFromU8(gunzipSync(new Uint8Array(bytes)));
}
const database = new Promise((resolve, reject) => {
  const req = indexedDB.open("curbside-public-offline", 1);
  req.onupgradeneeded = () => {
    req.result.createObjectStore("areas");
    req.result.createObjectStore("descriptors");
  };
  req.onsuccess = () => resolve(req.result);
  req.onerror = () => reject(req.error);
});
async function readStore(table, method, ...args) {
  const db = await database;
  return new Promise((resolve, reject) => {
    const r = db
      .transaction(table)
      .objectStore(table)
      [method](...args);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}
async function saveArea(area) {
  const key = area.lat.toFixed(3) + "," + area.lon.toFixed(3);
  const { records, ...descriptor } = area;
  const db = await database;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(["areas", "descriptors"], "readwrite");
    tx.objectStore("areas").put(records, key);
    tx.objectStore("descriptors").put({ ...descriptor, key }, key);
    tx.oncomplete = resolve;
    tx.onabort = () => reject(tx.error);
  });
}
async function bundled(lat, lon, meta) {
  const x = Math.floor((lon + 123) * 150),
    y = Math.floor((lat - 37) * 150);
  const names = [];
  for (let i = x - 1; i <= x + 1; i++)
    for (let j = y - 1; j <= y + 1; j++) {
      const name = i + "_" + j + ".gz";
      if (meta.files[name]) names.push(name);
    }
  return (await Promise.all(names.map((name) => fetchPack(name, false)))).flat();
}
async function fetchPack(name, binary) {
  if (cache.has(name)) return cache.get(name);
  const res = await fetch("packs/" + name.replace(/\.gz$/, ".pack"));
  if (!res.ok) throw Error("Could not read the bundled map.");
  const bytes = await res.arrayBuffer();
  let data;
  if (binary) {
    const raw = new Uint8Array(bytes);
    let str = "";
    for (let i = 0; i < raw.length; i += 16384)
      str += String.fromCharCode(...raw.subarray(i, i + 16384));
    data = btoa(str);
  } else {
    data = decode(bytes).trim().split("\n").filter(Boolean).map((line) => JSON.parse(line));
  }
  if (cache.size >= 50) cache.delete(cache.keys().next().value);
  cache.set(name, data);
  return data;
}
async function archives(lat, lon, meta, curb) {
  // A same-side snap can move at most 35 metres. Cross streets and the
  // opposite curb may be farther from the original point.
  const reach = curb === "here" ? 185 : 600;
  const x = (lon + 123) * 150;
  const y = (lat - 37) * 150;
  const dx = reach * 150 / 87900;
  const dy = reach * 150 / 111000;
  const names = [];
  for (let i = Math.floor(x - dx); i <= Math.floor(x + dx); i++)
    for (let j = Math.floor(y - dy); j <= Math.floor(y + dy); j++) {
      const name = `h${i}_${j}.gz`;
      if (meta.files[name]) names.push(name);
    }
  return [names.join(","), await Promise.all(names.map((name) => fetchPack(name, true)))];
}

let worker,
  serial = 0,
  fallbackReady,
  sentKey;
const calls = new Map();
function loadScript(url) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = url;
    script.onload = resolve;
    script.onerror = reject;
    document.head.append(script);
  });
}
async function engine(rows, meta, p, key, packed) {
  if (worker === undefined) {
    try {
      worker = new Worker("worker.js");
      worker.onmessage = (e) => {
        const r = calls.get(e.data.id);
        if (!r) return;
        calls.delete(e.data.id);
        e.data.error ? r.reject(Error(e.data.error)) : r.resolve(e.data.value);
      };
      worker.onerror = () => {
        worker.terminate();
        worker = null;
        for (const c of calls.values())
          c.resolve(engine(c.rows, c.meta, c.p, c.key, c.packed));
        calls.clear();
      };
    } catch {
      worker = null;
    }
  }
  if (!worker) {
    fallbackReady ??= loadScript("py/pyodide.js").then(() =>
      loadScript("runtime.js"),
    );
    await fallbackReady;
    return self.runOffline(rows, meta, p, key, packed);
  }
  return new Promise((resolve, reject) => {
    const id = ++serial;
    calls.set(id, { resolve, reject, rows, meta, p, key, packed });
    worker.postMessage({
      id,
      rows: sentKey === key ? null : rows,
      packed: sentKey === key ? null : packed,
      meta,
      p,
      key,
    });
    sentKey = key;
  });
}
let lastPoint,
  sequence = 0;
async function lookup(p) {
  const request = ++sequence;
  lastPoint = { lat: +p.lat, lon: +p.lon };
  const base = await manifest;
  const lat = +p.lat,
    lon = +p.lon;
  const descriptors = await readStore("descriptors", "getAll");
  const area = descriptors
    .filter(
      (a) => a.schema === base.schema && Math.hypot((lat - a.lat) * 111000, (lon - a.lon) * 87900) <= 100,
    )
    .sort((a, b) => b.downloaded.localeCompare(a.downloaded))[0];
  const [saved, [archiveKey, packed]] = await Promise.all([
    area ? readStore("areas", "get", area.key) : bundled(lat, lon, base),
    archives(lat, lon, base, p.curb),
  ]);
  const useLiveTickets = area && area.latest >= base.latest;
  const rows = area && !useLiveTickets ? saved.filter((row) => row[0] !== "t") : saved;
  const { files, ...small } = base;
  const codes = new Set(base.types.map(([code]) => code));
  const meta = useLiveTickets
    ? { ...small, liveFirst: area.first, latest: area.latest,
        types: [...base.types, ...(area.types || []).filter(([code]) => !codes.has(code))] }
    : small;
  const key = area
    ? area.key + area.downloaded
    : base.version +
      ":" +
      Math.floor((lon + 123) * 150) +
      ":" +
      Math.floor((lat - 37) * 150);
  const result = await engine(rows, meta, p, key + ":" + archiveKey, packed);
  if (request === sequence) {
    $("offlineDate").textContent =
      (area ? "Nearby download · " : "Bundled city map · ") +
      "tickets through " +
      meta.latest;
    $("spaceCount").textContent =
      (result.spaces != null
        ? result.spaces + " mapped spaces in this curb zone. "
        : "") + "Live occupancy is unknown.";
  }
  return result;
}
async function attachMap(map) {
  const r = await fetch("packs/streets.pack");
  if (!r.ok) throw Error("Offline streets unavailable.");
  const lines = JSON.parse(decode(await r.arrayBuffer())).map(
    ([name, parts]) => {
      const paths = parts.map((line) => line.map(([x, y]) => [y, x]));
      return { bounds: L.latLngBounds(paths.flat()), paths, name };
    },
  );
  const layer = L.layerGroup().addTo(map),
    pen = L.canvas({ padding: 0.3 });
  const draw = () => {
    layer.clearLayers();
    const bounds = map.getBounds().pad(0.15),
      zoom = map.getZoom();
    const labels = new Set(),
      anchors = [];
    const step = zoom < 13 ? 5 : zoom < 14 ? 2 : 1;
    for (let i = 0; i < lines.length; i += step) {
      const line = lines[i];
      if (bounds.intersects(line.bounds)) {
        L.polyline(line.paths, {
          renderer: pen,
          color: zoom < 15 ? "#b6c7c5" : "#ffffff",
          weight: zoom < 15 ? 1.8 : 8,
          interactive: false,
        })
          .addTo(layer)
          .bringToBack();
        const mid = line.bounds.getCenter(),
          point = map.latLngToContainerPoint(mid);
        if (
          zoom >= 15 &&
          line.name &&
          !labels.has(line.name) &&
          map.getBounds().contains(mid) &&
          anchors.every(
            (p) =>
              Math.abs(p.x - point.x) > 100 || Math.abs(p.y - point.y) > 28,
          )
        ) {
          labels.add(line.name);
          anchors.push(point);
          L.tooltip({
            className: "road-name",
            permanent: true,
            direction: "center",
            interactive: false,
            opacity: 1,
          })
            .setLatLng(mid)
            .setContent(document.createTextNode(line.name))
            .addTo(layer);
        }
      }
    }
  };
  map.on("moveend", draw);
  draw();
  map.attributionControl.addAttribution("Streets · SF Public Works");
}
async function locate() {
  if (!Capacitor.isNativePlatform()) {
    return new Promise((resolve, reject) =>
      navigator.geolocation.getCurrentPosition(resolve, reject, {
        enableHighAccuracy: true,
        timeout: 15000,
      }),
    );
  }
  const perm = await Geolocation.requestPermissions({
    permissions: ["location"],
  });
  if (perm.location !== "granted" && perm.coarseLocation !== "granted")
    throw Error("Location permission was declined.");
  return Geolocation.getCurrentPosition({
    enableHighAccuracy: true,
    timeout: 15000,
  });
}
function wire() {
  const refresh = $("dataRefresh");
  if (refresh)
    refresh.onclick = async () => {
      if (!lastPoint) return;
      const { lat, lon } = lastPoint;
      const status = (text) => {
        $("offlineStatus").textContent = text;
      };
      refresh.disabled = true;
      try {
        status("Checking the latest published coverage…");
        const newArea = await capture(lat, lon, await manifest, status);
        await saveArea(newArea);
        status(
          "Nearby data saved for offline use. Tickets through " +
            newArea.latest +
            ".",
        );
        window.dispatchEvent(new Event("offline-data-updated"));
      } catch (error) {
        status(
          "Refresh did not finish. Your previous map is available. " +
            error.message,
        );
      } finally {
        refresh.disabled = false;
      }
    };
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href^='https://']");
    if (a && Capacitor.isNativePlatform()) {
      e.preventDefault();
      Browser.open({ url: a.href }).catch(() => window.open(a.href, "_blank"));
    }
  });
}
window.CurbsideMobile = {
  lookup,
  attachMap,
  locate,
  copy: (text) =>
    Capacitor.isNativePlatform()
      ? Clipboard.write({ string: text })
      : navigator.clipboard.writeText(text),
};
wire();
