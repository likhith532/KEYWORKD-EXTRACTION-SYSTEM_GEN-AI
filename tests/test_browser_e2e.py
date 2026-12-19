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


@pytest.mark.browser
def test_persistent_document_versions_restore_and_insights_in_browser(monkeypatch):
    """Exercise the persistent research workflow through Chromium and real Flask routes."""
    from contextlib import contextmanager
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    import persistence.database as database
    from persistence.models import Base

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def test_session_scope():
        session = Session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    class DeterministicExtractor:
        METHODS = ("keybert", "yake", "rake", "ensemble")

        def __init__(self):
            self.calls = 0

        def extract_all(self, text, top_n=10, diversity=0.5):
            self.calls += 1
            variant = {
                1: "climate policy",
                2: "renewable energy",
            }.get(self.calls, "public health")
            rows = [
                ("shared research", 0.95),
                (variant, 0.82),
            ]
            return {method: rows[:top_n] for method in self.METHODS}

        def extract(self, text, method="ensemble", top_n=10, diversity=0.5):
            return self.extract_all(text, top_n, diversity)[method]

    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setattr(database, "session_scope", test_session_scope)
    extractor = DeterministicExtractor()
    monkeypatch.setattr(app_module, "get_extractor", lambda: extractor)
    app_module.app.config.update(TESTING=True)

    server = make_server("127.0.0.1", 0, app_module.app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(f"http://127.0.0.1:{server.server_port}", wait_until="networkidle")
            page.locator('.nav-item[data-view="analyze"]').click()
            page.locator("#view-analyze").wait_for(state="visible")

            first_text = (
                b"Climate policy research examines renewable energy transitions, "
                b"public institutions, emissions targets and long-term sustainability."
            )
            page.locator("#document-file").set_input_files({
                "name": "climate-research.txt",
                "mimeType": "text/plain",
                "buffer": first_text,
            })
            page.locator("#upload-document-btn").click()
            page.get_by_text("Document saved to Research Library.", exact=False).wait_for()

            page.locator('.nav-item[data-view="library"]').click()
            page.locator("[data-analyze-document]").first.wait_for()
            page.locator("[data-analyze-document]").first.click()
            page.get_by_text("Saved analysis version 1", exact=False).wait_for()

            page.locator('.nav-item[data-view="library"]').click()
            page.locator("[data-analyze-document]").first.wait_for()
            page.locator("[data-analyze-document]").first.click()
            page.get_by_text("Saved analysis version 2", exact=False).wait_for()

            page.locator('.nav-item[data-view="library"]').click()
            page.locator("[data-view-versions]").first.wait_for()
            page.locator("[data-view-versions]").first.click()
            page.locator(".version-row").nth(1).wait_for()
            assert page.locator(".version-row").count() == 2
            page.locator("#compare-versions-btn").click()
            page.get_by_text("Added 1", exact=False).wait_for()
            page.locator("#version-diff").get_by_text("renewable energy", exact=False).wait_for()

            page.locator(".version-row button").nth(1).click()
            page.wait_for_function("document.querySelectorAll('.version-row').length === 3")
            assert page.locator(".version-row").count() == 3

            second_text = (
                b"Public health research evaluates community prevention, clinical access, "
                b"health systems, evidence quality and population outcomes."
            )
            page.locator('.nav-item[data-view="analyze"]').click()
            page.locator("#document-file").set_input_files({
                "name": "health-research.txt",
                "mimeType": "text/plain",
                "buffer": second_text,
            })
            page.locator("#upload-document-btn").click()
            page.get_by_text("Document saved to Research Library.", exact=False).wait_for()
            page.locator('.nav-item[data-view="library"]').click()
            health_row = page.locator("#library-table tr").filter(has_text="health-research")
            health_row.locator("[data-analyze-document]").wait_for()
            health_row.locator("[data-analyze-document]").click()
            page.get_by_text("Saved analysis version 1", exact=False).wait_for()

            page.locator('.nav-item[data-view="dashboard"]').click()
            page.wait_for_function(
                "() => document.querySelector('#insight-documents')?.textContent === '2' "
                "&& document.querySelector('#insight-analyses')?.textContent === '4'"
            )
            assert page.locator("#insight-documents").inner_text() == "2"
            assert page.locator("#insight-analyses").inner_text() == "4"
            assert page.locator("#insight-top-keywords").get_by_text("shared research").count() == 1
            assert page.locator("#insight-trends").inner_text().strip()
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
        engine.dispose()
