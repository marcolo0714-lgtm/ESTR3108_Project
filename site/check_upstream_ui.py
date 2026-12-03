"""Offline UI fixture only; does not publish or create upstream experiment results."""
from pathlib import Path
from playwright.sync_api import sync_playwright


def check():
    root = Path(__file__).resolve().parent
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="chrome")
        page = browser.new_page()
        page.route("http://**/*", lambda route: route.abort())
        page.route("https://**/*", lambda route: route.abort())
        page.goto((root / "index.html").as_uri())
        page.wait_for_selector("#run-select")
        page.evaluate("""() => {
          const fixture = structuredClone(experiments[0]);
          fixture.config.run_id = 'OFFLINE_UI_FIXTURE_UPSTREAM';
          fixture.config.implementation = 'upstream_modified';
          fixture.config.source_manifest = {FinMem:{repository:'pipiku915/FinMem-LLM-StockTrading',commit:'a'.repeat(40)}};
          fixture.config.sizing_policy = 'OFFLINE UI FIXTURE: BUY 100%, SELL 0%, HOLD unchanged';
          fixture.records[0].behaviour.native_state = {summary:'OFFLINE TEST FIXTURE'};
          fixture.records[0].behaviour.citation_note = 'Native memory references retained';
          experiments.push(fixture); useExperiment(fixture); render();
        }""")
        assert "Modified upstream implementations" in page.locator("#run-select").inner_text()
        page.get_by_role("button", name="Experiment details", exact=True).click()
        detail = page.locator("#details-content")
        assert "not an exact reproduction" in detail.inner_text()
        assert detail.locator('a[href*="github.com/pipiku915"]').count() == 1
        page.get_by_role("button", name="Close details", exact=True).click()
        page.locator("#explore-why").click()
        page.get_by_text("Native workflow state and memory", exact=True).wait_for()
        assert "modified upstream implementations" in page.locator(".explorer-heading").inner_text().lower()
        browser.close()
    print("Offline UI fixture passed; fixture data was not written to experiment files.")


if __name__ == "__main__":
    check()
