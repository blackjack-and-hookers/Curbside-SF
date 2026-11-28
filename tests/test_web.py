"""Exercise geolocation and privacy in the static build at a project URL."""

import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parents[1] / "dist/web"


@pytest.mark.skipif(
    not (SITE / "index.html").exists(), reason="requires the static web build"
)
def test_project_site_geolocation_offline_and_private_garage(tmp_path):
    (tmp_path / "Curbside-SF").symlink_to(SITE, target_is_directory=True)
    handler = partial(SimpleHTTPRequestHandler, directory=tmp_path)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as playwright:
                if not Path(playwright.chromium.executable_path).exists():
                    pytest.skip(
                        "Install Chromium with uv run playwright install chromium"
                    )
                with playwright.chromium.launch() as browser:
                    context = browser.new_context(
                        geolocation={
                            "latitude": 37.7614,
                            "longitude": -122.4219,
                            "accuracy": 10,
                        },
                        permissions=["geolocation"],
                        viewport={"width": 375, "height": 820},
                    )
                    page = context.new_page()
                    base = f"http://127.0.0.1:{server.server_port}/Curbside-SF/"
                    page.goto(base)
                    expect(page.locator("#status")).to_have_text("", timeout=30000)
                    page.get_by_role("button", name="Use my location").click()
                    expect(page.locator("#origin")).to_contain_text("GPS estimate")
                    expect(page.locator("#street")).to_have_text(
                        "Valencia St", timeout=30000
                    )
                    expect(page.locator("#count")).to_have_text(re.compile(r"\d[\d,]*"))
                    expect(page.locator("#verdictTitle")).not_to_have_text(
                        "Checking rules…"
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                    expect(page.locator("#tickets")).to_have_value("all")
                    expect(page.locator("#riskRows tbody tr")).to_have_count(7)
                    page.locator("#filter").select_option("total")
                    page.locator("#tickets").select_option("type:TRC7.2.22")
                    expect(page.locator("#status")).to_have_text("", timeout=30000)
                    expect(page.locator("#count")).to_have_text(re.compile(r"[1-9][\d,]*"))
                    page.locator("#tickets").select_option("all")

                    page.locator(".parking-reminders summary").click()
                    page.locator("#reminderKind").select_option("pay")
                    page.locator("#reminderSource").select_option("manual")
                    page.locator("#reminderMinutes").fill("1")
                    page.get_by_role("button", name="Save reminder").click()
                    expect(page.locator("#reminderAlert")).to_contain_text(
                        "Feed the meter"
                    )
                    with page.expect_download() as download:
                        page.get_by_role("button", name="Add to calendar").click()
                    event = download.value.path().read_text()
                    assert "SUMMARY:Feed the meter" in event and "BEGIN:VALARM" in event

                    page.get_by_role("button", name="Save city map offline").click(
                        timeout=45000
                    )
                    expect(page.locator("#cacheStatus")).to_contain_text(
                        "City map saved", timeout=90000
                    )
                    context.set_offline(True)
                    page.goto(base)
                    expect(page.locator("#status")).to_have_text("", timeout=60000)
                    page.get_by_role("button", name="Use my location").click()
                    expect(page.locator("#street")).to_have_text(
                        "Valencia St", timeout=60000
                    )
                    expect(page.locator("#count")).to_have_text(re.compile(r"\d[\d,]*"))
                    page.locator(".parking-reminders summary").click()
                    expect(page.locator("#reminderList")).to_contain_text(
                        "Feed the meter"
                    )

                    context.set_offline(False)
                    traffic = []
                    page.on(
                        "request",
                        lambda request: traffic.append(
                            (request.url, request.post_data, request.all_headers())
                        ),
                    )
                    page.get_by_role("link", name="My cars").click()
                    page.locator("#plate").fill("QAONLY123")
                    page.locator("#vin").fill("AAATEST0000000001")
                    page.get_by_role("button", name="Save car").click()
                    expect(page.locator(".garageRow")).to_contain_text("QAONLY123")
                    page.reload()
                    expect(page.locator(".garageRow")).to_contain_text("QAONLY123")
                    assert context.cookies() == []
                    assert not any(
                        "QAONLY123" in str(record) or "AAATEST" in str(record)
                        for record in traffic
                    )
        finally:
            server.shutdown()
            worker.join(timeout=5)
