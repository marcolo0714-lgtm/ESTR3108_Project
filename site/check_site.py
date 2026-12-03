"""Verify both recorded runs over file:// and HTTP, including responsive controls."""
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check():
    root = Path(__file__).resolve().parent
    bundle = json.loads((root / 'data/experiments.json').read_text(encoding='utf-8'))
    runs = bundle['runs']
    november = next(run for run in runs if run['config']['decision_start'].startswith('2026-11'))
    shots = Path('C:/workspace/trading-lab-qa'); shots.mkdir(parents=True, exist_ok=True)
    errors = []
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(root / 'dist')))
    Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_port}'
    cash = lambda value: f'${value:,.2f}'

    def ready(page, run):
        page.wait_for_function('(id) => typeof data !== "undefined" && data.config.run_id === id', arg=run['config']['run_id'])
        assert page.locator('#run-select').input_value() == run['config']['run_id']
        assert page.locator('.error').count() == 0

    def results(page, run, base):
        page.goto(base + '#results?run=' + run['config']['run_id'])
        ready(page, run)
        page.get_by_role('heading', name='Performance at a glance').wait_for()
        assert page.locator('#run-select option').count() == len(runs)
        page.locator('[data-scope="all"]').click()
        metrics = [run['summary'][name]['metrics'] for name in ('FinMem','FinAgent','TradingAgents')] + [run['benchmark']['metrics']]
        for i, metric in enumerate(metrics):
            assert page.locator('tbody tr').nth(i).locator('td').nth(1).inner_text() == cash(metric['final_equity'])
        expected_paths = 2 if all(record['decision']['action'] == 'HOLD' for record in run['records']) else 4
        assert page.locator('[data-equity-series]').count() == expected_paths
        assert page.locator('.stat').last.locator('strong').inner_text() == f"${run['cost']['billed']:.4f}"
        if any(r['decision']['action'] != 'HOLD' for r in run['records']):
            mixed = {(r['stock'],r['decision_date']) for r in run['records'] if r['decision']['action'] != 'HOLD'}
            assert page.locator('.matrix .has-trade').count() == len(mixed)
            assert 'Different decisions.' in page.locator('h1').inner_text()
        else:
            assert page.locator('.matrix .has-trade').count() == 0
            assert 'stay in cash.' in page.locator('h1').inner_text()
        for stock in run['config']['stocks']:
            page.locator(f'[data-scope="{stock}"]').click()
            for i, name in enumerate(('FinMem','FinAgent','TradingAgents')):
                assert page.locator('tbody tr').nth(i).locator('td').nth(1).inner_text() == cash(run['summary'][name]['per_stock'][stock]['final_equity'])
        page.locator('[data-scope="all"]').click()
        page.get_by_role('button', name='Experiment details', exact=True).click()
        assert page.locator('#details-dialog').evaluate('(element) => element.open')
        assert page.locator('.export-link').get_attribute('href') == run['download_path']
        assert f"${run['cost']['reserved']:.8f}" in page.locator('#details-content').inner_text()
        page.get_by_role('button', name='Close details', exact=True).click()
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')

    def explorer(page, run, base):
        for stock in run['config']['stocks']:
            days = sorted({r['decision_date'] for r in run['records']})
            for day in days:
                page.goto(base + '#explorer?run=' + run['config']['run_id'] + '&stock=' + stock + '&date=' + day)
                ready(page, run)
                page.wait_for_function('([stock,day]) => document.querySelector(".historical-chart")?.getAttribute("src").includes(stock+"_"+day)', arg=[stock,day])
                assert page.locator('.news-item').count() == 8
                assert page.locator('.stage').count() == sum(len(r['logs']) for r in run['records'] if r['stock'] == stock and r['decision_date'] == day)
                page.locator('.historical-chart').evaluate('(image) => image.decode()')
                for name in ('FinMem','FinAgent','TradingAgents'):
                    record = next(r for r in run['records'] if r['stock'] == stock and r['decision_date'] == day and r['framework'] == name)
                    card = page.locator('#framework-' + name)
                    assert card.locator('.hold').inner_text() == record['decision']['action']
                    assert card.locator('.mini-accounts strong').first.inner_text() == cash(record['execution']['portfolio_after']['cash'])
        print('Verified 15 stock/dates for', run['config']['run_id'], flush=True)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, channel='chrome')
            offline = browser.new_context(viewport={'width':1440,'height':1100})
            offline.route('http://**/*', lambda route: route.abort())
            offline.route('https://**/*', lambda route: route.abort())
            local = offline.new_page(); local.set_default_timeout(15000)
            local.on('pageerror', lambda error: errors.append(str(error)))
            for folder in (root, root / 'dist'):
                base = (folder / 'index.html').as_uri()
                for run in runs:
                    results(local, run, base)
                print('All completed local experiments loaded from', folder.name, flush=True)
            base = (root / 'index.html').as_uri()
            results(local, runs[0], base)
            local.screenshot(path=str(shots/'september-results-desktop.png'), full_page=True)
            local.locator('#explore-why').click()
            local.locator('.framework').first.wait_for()
            assert local.locator('#framework-FinMem .hold').inner_text() == next(r['decision']['action'] for r in runs[0]['records'] if r['framework']=='FinMem' and r['stock']=='AAPL' and r['decision_date']==runs[0]['config']['decision_start'])
            local.screenshot(path=str(shots/'september-explorer-desktop.png'), full_page=True)
            local.locator('.stage').first.locator('summary').first.click()
            local.locator('.raw-log').first.locator('summary').click()
            local.wait_for_function("document.querySelector('.raw-content').textContent.length > 50")
            if local.locator('.chip[data-ref]').count():
                local.locator('.chip[data-ref]').first.click(); local.wait_for_selector('.highlight')
            local.locator('#run-select').select_option(november['config']['run_id']); ready(local, november)
            assert local.locator('#day-select').input_value() == november['config']['decision_start']
            assert local.locator('#framework-FinMem .hold').inner_text() == 'HOLD'
            local.go_back(); ready(local, runs[0])
            assert local.locator('#framework-FinMem .hold').inner_text() == next(r['decision']['action'] for r in runs[0]['records'] if r['framework']=='FinMem' and r['stock']=='AAPL' and r['decision_date']==runs[0]['config']['decision_start'])
            # Old date-only bookmarks still select November.
            local.goto(base + '#explorer?stock=NVDA&date=2026-11-20'); ready(local, november)
            assert local.locator('#day-select').input_value() == '2026-11-20'
            local.goto(base); ready(local, runs[0])
            offline.close()

            page = browser.new_page(viewport={'width':1440,'height':1100})
            page.set_default_timeout(15000); page.on('pageerror', lambda error: errors.append(str(error)))
            for run in runs:
                results(page, run, origin + '/')
                explorer(page, run, origin + '/')
            results(page, november, origin + '/')
            print('Desktop HTTP checks complete; checking mobile layouts', flush=True)
            page.screenshot(path=str(shots/'november-results-desktop.png'), full_page=True)
            mobile = browser.new_page(viewport={'width':390,'height':844}, is_mobile=True, has_touch=True)
            mobile.set_default_timeout(15000); mobile.on('pageerror', lambda error: errors.append(str(error)))
            for run in runs:
                print('Mobile run:', run['config']['run_id'], flush=True)
                results(mobile, run, (root/'index.html').as_uri())
                mobile.screenshot(path=str(shots/(run['config']['run_id']+'-mobile.png')), full_page=True)
                mobile.locator('#explore-why').click()
                mobile.locator('.framework.active-framework').wait_for()
                mobile.get_by_role('tab', name='TradingAgents', exact=True).click()
                assert mobile.locator('#framework-TradingAgents').is_visible()
                assert not mobile.locator('#framework-FinMem').is_visible()
                mobile.get_by_role('tab', name='TradingAgents', exact=True).press('ArrowLeft')
                assert mobile.locator('#framework-FinAgent').is_visible()
                assert not mobile.evaluate('document.documentElement.scrollWidth > innerWidth')
            assert not errors, errors
            print('Closing browser after all assertions passed', flush=True)
            browser.close()
            print('Browser QA passed: file and HTTP bundles, completed runs, all stock/date combinations, metrics/costs, run switching, logs, available citations, mobile tabs and no overflow.')
    finally:
        # Browser failures must not conceal their traceback behind a shutdown wait.
        Thread(target=server.shutdown, daemon=True).start()
        server.server_close()


if __name__ == '__main__':
    check()
