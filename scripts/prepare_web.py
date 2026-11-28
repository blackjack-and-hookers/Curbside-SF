"""Prepare the shared browser app for deployment under a GitHub Pages project path."""

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist/web"


def prepare():
    shutil.copytree(ROOT / "mobile/www", OUT, dirs_exist_ok=True)
    shutil.copytree(
        ROOT / "web",
        OUT,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("reminders.html"),
    )
    for name in ("index.html", "garage.html"):
        path = OUT / name
        page = path.read_text().replace('="/static/', '="static/')
        page = page.replace('src="/mobile.js"', 'src="mobile.js"')
        page = page.replace('href="/garage.html"', 'href="garage.html"')
        page = page.replace('href="/index.html"', 'href="./"')
        page = page.replace(
            "  </body>",
            '    <script src="offline-cache.js" defer></script>\n  </body>',
        )
        if name == "index.html":
            page = page.replace(
                "  </head>",
                '    <link rel="stylesheet" href="reminders.css" />\n  </head>',
            )
            page = page.replace(
                '    <script src="static/app.js"></script>',
                '    <script src="reminders.js"></script>\n    <script src="static/app.js"></script>',
            )
            anchor = "          </details>\n        </section>\n      </div>"
            page = page.replace(
                anchor,
                anchor.replace(
                    "        </section>",
                    (ROOT / "web/reminders.html").read_text() + "        </section>",
                ),
                1,
            )
            page = page.replace(
                '<nav aria-label="Vehicles">',
                '<nav aria-label="Main"><a class="official" href="analysis.html">Analysis</a>',
            )
            page = page.replace(
                '<button id="dataRefresh">',
                '<button id="saveOffline" hidden>Save city map offline</button>'
                '<button id="dataRefresh">',
            )
            page = page.replace(
                '<p id="offlineStatus"',
                '<p id="cacheStatus" role="status"></p><p id="offlineStatus"',
            )
        else:
            page = page.replace(
                "    <title>",
                '    <meta http-equiv="Content-Security-Policy" '
                "content=\"default-src 'self'; connect-src 'none'; form-action 'none'; "
                "object-src 'none'; base-uri 'none'\" />\n    <title>",
            )
            page = page.replace("Saved on this device", "Saved in this browser")
            page = page.replace(
                "Clearing app data or uninstalling the app removes saved cars.",
                "Plates and VINs stay in this browser. Clearing this site’s data removes saved cars.",
            )
            # The browser garage needs only the local IndexedDB and Clipboard code.
            page = page.replace('    <script src="mobile.js"></script>\n', "")
        path.write_text(page)

    css = OUT / "static/style.css"
    css.write_text(
        css.read_text().replace("url(/static/vendor/", "url(vendor/")
        + "\n.mast { height: auto; min-height: 64px; padding-block: 10px; }\n"
    )
    # Include the local map engine and shared application shell in the offline install.
    shell = [
        "index.html",
        "garage.html",
        "analysis.html",
        "analysis.css",
        "analysis.js",
        "offline-cache.js",
        "reminders.js",
        "reminders.css",
        "mobile.js",
        "worker.js",
        "runtime.js",
        "packs/manifest.json",
        "packs/streets.pack",
        "static/style.css",
        "static/app.js",
        "static/garage.js",
        "static/vendor/leaflet/leaflet.css",
        "static/vendor/leaflet/leaflet.js",
    ]
    for folder in ("py", "static/vendor/barlow", "static/vendor/leaflet/images"):
        shell.extend(
            str(path.relative_to(OUT))
            for path in sorted((OUT / folder).glob("*"))
            if path.is_file()
        )
    source = (OUT / "service-worker.js").read_text()
    build = hashlib.sha256(source.encode())
    for name in shell:
        with (OUT / name).open("rb") as asset:
            build.update(hashlib.file_digest(asset, "sha256").digest())
    (OUT / "service-worker.js").write_text(
        source.replace('"__VERSION__"', json.dumps(build.hexdigest()[:16])).replace(
            '"__SHELL__"', json.dumps(shell)
        )
    )


if __name__ == "__main__":
    prepare()
