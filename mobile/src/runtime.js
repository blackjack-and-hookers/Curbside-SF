// Runs in a dedicated worker where the platform supports it.
let pythonReady;
async function offlineRuntime() {
  const url = new URL("py/", self.location.href);
  // The worker and fallback page both live at the root of the app.
  const runtime = await self.loadPyodide({ indexURL: url.href });
  const resources = [
    ["/home/pyodide/parking.py", "parking.py"],
    ["/home/pyodide/citation_stats.py", "citation_stats.py"],
    ["/home/pyodide/offline.py", "offline.py"],
    ["/usr/share/zoneinfo/America/Los_Angeles", "pacific.tzif"],
  ];
  runtime.FS.mkdirTree("/usr/share/zoneinfo/America");
  for (const [dest, src] of resources) {
    const r = await fetch(new URL(src, url));
    if (!r.ok) throw Error("Missing offline engine resource: " + src);
    runtime.FS.writeFile(dest, new Uint8Array(await r.arrayBuffer()));
  }
  runtime.runPython(
    "import sys,json,zoneinfo\nsys.path.insert(0,'/home/pyodide')\nzoneinfo.reset_tzpath(['/usr/share/zoneinfo'])\nfrom offline import lookup",
  );
  return runtime;
}
let loadedKey;
self.runOffline = async function (records, meta, p, key, packed) {
  pythonReady ??= offlineRuntime();
  const rt = await pythonReady;
  if (loadedKey !== key) {
    rt.globals.set("bundle_json", JSON.stringify([records, meta, packed]));
    rt.runPython("offline_rows, offline_meta, archives = json.loads(bundle_json)");
    rt.globals.delete("bundle_json");
    loadedKey = key;
  }
  rt.globals.set("query_json", JSON.stringify(p));
  try {
    return JSON.parse(
      rt.runPython(
        "json.dumps(lookup(offline_rows, offline_meta, json.loads(query_json), archives))",
      ),
    );
  } finally {
    rt.globals.delete("query_json");
  }
};
