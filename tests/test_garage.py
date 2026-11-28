"""Browser integration test for the private, browser-owned vehicle garage."""

import threading
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from app import app


def test_private_garage_survives_reload():
    with sync_playwright() as playwright:
        if not Path(playwright.chromium.executable_path).exists():
            pytest.skip("Install Chromium with uv run playwright install chromium")
        server = make_server("127.0.0.1", 0, app)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with playwright.chromium.launch() as browser:
                context = browser.new_context(
                    permissions=["clipboard-read", "clipboard-write"]
                )
                page = context.new_page()
                traffic = []
                page.on("request", lambda r: traffic.append((r.url, r.post_data)))
                page.goto(f"http://127.0.0.1:{server.server_port}/garage")
                for i in range(2):
                    page.fill("#nickname", f"Car {i}")
                    page.fill("#plate", f"TESTCAR{i}")
                    page.fill("#vin", f"ZZZTEST000000000{i}")
                    page.click("#save")
                    page.wait_for_function(
                        "n => document.querySelectorAll('.garageRow').length===n",
                        arg=i + 1,
                    )
                page.reload()
                first = page.locator(".garageRow").first
                first.get_by_text("Copy VIN ending").click()
                assert page.evaluate("navigator.clipboard.readText()") == "00000"
                first.get_by_text("Edit").click()
                assert page.locator("#plate").input_value() == "TESTCAR0"
                page.fill("#nickname", "Updated car")
                page.click("#save")
                saved = page.locator(".garageRow").filter(has_text="Updated car")
                saved.get_by_text("Remove").click()
                page.click("#keep")
                assert saved.count() == 1
                saved.get_by_text("Remove").click()
                page.click("#confirmRemove")
                page.wait_for_function(
                    "document.querySelectorAll('.garageRow').length===1"
                )
                assert not any(
                    "TESTCAR" in str(r) or "ZZZTEST" in str(r) for r in traffic
                )
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()
