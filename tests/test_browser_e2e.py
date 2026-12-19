"""Real Chromium smoke test for the Flask UI and API."""
import threading
import time
import pytest
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
import app as app_module

@pytest.mark.browser
def test_browser_extract_and_copy_with_yake():
    server = make_server("127.0.0.1", 0, app_module.app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
            page = context.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}", wait_until="networkidle")
            assert page.title() == "Keyword Extraction System"
            assert page.locator('.nav-item[data-view="analytics"]').count() == 0
            assert page.locator("#document-file").count() == 1
            assert page.locator("#upload-document-btn").count() == 1
            assert page.locator("#upload-document-btn").is_disabled() is False
            assert page.locator('.nav-item[data-view="history"]').count() == 1
            assert page.locator('.nav-item[data-view="library"]').count() == 1
            page.locator('.nav-item[data-view="analyze"]').click()
            page.locator("#view-analyze").wait_for(state="visible", timeout=5000)
            assert "active" in page.locator("#view-analyze").get_attribute("class")
            page.locator("#source-text").fill(
                "The central bank reviewed inflation, interest rates, consumer prices, "
                "employment, housing demand and economic growth. Financial markets "
                "reacted to the monetary policy announcement."
            )
            page.locator('input[name="method"][value="yake"]').check()
            page.locator("#extract-btn").click()
            page.locator("#results-section").wait_for(state="visible", timeout=30000)
            assert page.locator(".keyword").count() > 0
            assert "Extraction completed successfully" in page.locator("#status").inner_text()
            expected_keyword = page.locator(".keyword strong").first.inner_text()
            page.locator("#copy-btn").click()
            copied_text = page.evaluate("navigator.clipboard.readText()")
            assert copied_text.strip(), "Copy button left the clipboard empty"
            assert expected_keyword in copied_text, "Clipboard does not contain the displayed keyword"
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
