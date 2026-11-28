"""Build identical self-contained web assets for the two native containers."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from mobile.export import export


def prepare():
    export()
    manifest = json.loads((ROOT / "data/mobile/manifest.json").read_text())
    out = HERE / "www"
    out.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "static", out / "static", dirs_exist_ok=True)
    packs = out / "packs"
    if packs.exists():
        shutil.rmtree(packs)
    shutil.copytree(ROOT / "data/mobile" / manifest["version"], packs)
    # Android aapt expands .gz assets and removes their suffix.
    for compressed in packs.glob("*.gz"):
        compressed.rename(compressed.with_suffix(".pack"))
    notices = out / "licenses"
    shutil.copytree(HERE / "licenses", notices, dirs_exist_ok=True)
    for library in (
        "@capacitor/core",
        "@capacitor/browser",
        "@capacitor/geolocation",
        "@capacitor/clipboard",
        "fflate",
    ):
        shutil.copyfile(
            HERE / "node_modules" / library / "LICENSE",
            notices / (library.replace("@", "").replace("/", "-") + ".txt"),
        )
    runtime = out / "py"
    runtime.mkdir(exist_ok=True)
    (runtime / "Los_Angeles").unlink(missing_ok=True)
    for name in (
        "pyodide.js",
        "pyodide.asm.js",
        "pyodide.asm.wasm",
        "python_stdlib.zip",
        "pyodide-lock.json",
    ):
        shutil.copyfile(HERE / "node_modules/pyodide" / name, runtime / name)
    shutil.copyfile(
        Path("/usr/share/zoneinfo/America/Los_Angeles"), runtime / "pacific.tzif"
    )
    shutil.copyfile(ROOT / "parking.py", runtime / "parking.py")
    shutil.copyfile(HERE / "src/offline.py", runtime / "offline.py")
    for name in ("worker.js", "runtime.js"):
        shutil.copyfile(HERE / "src" / name, out / name)
    subprocess.run(
        [
            "npx",
            "--no-install",
            "esbuild",
            "src/client.js",
            "--bundle",
            "--outfile=www/mobile.js",
            "--format=iife",
            "--target=es2020",
        ],
        cwd=HERE,
        check=True,
    )
    for name in ("index", "garage"):
        s = (
            (ROOT / "templates" / (name + ".html"))
            .read_text()
            .replace('href="/garage"', 'href="/garage.html"')
            .replace('href="/"', 'href="/index.html"')
        )
        script = (
            '    <script src="/static/'
            + ("app" if name == "index" else "garage")
            + '.js"></script>'
        )
        assert script in s
        s = s.replace(script, '    <script src="/mobile.js"></script>\n' + script)
        if name == "index":
            a = (
                s.index("<label\n            >History range")
                if "<label\n            >History range" in s
                else s.index("<label>History range")
            )
            b = s.index("</select", a)
            c = s.index(">", s.index("</label", b)) + 1
            s = s[:a] + '<input type="hidden" id="historyRange" value="all">' + s[c:]
            s = s.replace(
                '<p id="status" role="status"></p>',
                """<section class="offlineControls"><div><b>Offline parking guide</b><p id="offlineDate">Loading the city map…</p></div>
            <button id="dataRefresh">Refresh nearby from DataSF</button><p id="offlineStatus" role="status">Downloads the latest published rules and 90 days of tickets around the selected location.</p></section><p id="status" role="status"></p>""",
            )
            s = s.replace(
                '<p id="active"></p>', '<p id="spaceCount"></p><p id="active"></p>'
            )
        else:
            s = (
                s.replace("Saved on this browser", "Saved on this device")
                .replace("in this browser", "on this device")
                .replace(
                    "Use a private browser profile on a device you control. Clearing site data removes saved cars.",
                    "Clearing app data or uninstalling the app removes saved cars.",
                )
            )
        (out / (name + ".html")).write_text(s)
    css = out / "static/style.css"
    with css.open("a") as f:
        f.write(
            "\n.offlineControls{background:#e6f1ed;border:1px solid #c5d8ce;border-radius:10px;padding:12px 16px;margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.offlineControls p{margin:0;font-size:.85rem}#offlineStatus{width:100%}body{padding-bottom:env(safe-area-inset-bottom)}"
        )


if __name__ == "__main__":
    prepare()
