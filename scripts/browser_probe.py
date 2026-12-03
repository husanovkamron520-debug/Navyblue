"""Open the Mini App in headless Chromium with a mocked Telegram + real API builders and report what happens."""
import json
import os
import re
import sys
import traceback
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.getcwd())
import supply_chain_api as api  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

LINES = []


def log(*parts):
    LINES.append(" ".join(str(p) for p in parts))


def sample_from_tests():
    try:
        import tests.test_supply_chain_api as module
    except Exception as exc:  # noqa: BLE001
        log("tests import failed:", repr(exc)[:120])
        return None
    for name in dir(module):
        fn = getattr(module, name)
        if callable(fn) and re.search(r"snapshot|sample|fixture|make_data", name, re.I) and not name.startswith("Test"):
            try:
                value = fn()
            except Exception:  # noqa: BLE001
                continue
            if isinstance(value, dict) and isinstance(value.get("products"), dict) and len(value["products"]) >= 3:
                log("sample snapshot taken from tests:", name, "products:", len(value["products"]))
                return value
    return None


def fallback_sample():
    products = {}
    for i in range(1, 13):
        sku = f"P-{i:03d}"
        products[sku] = {"sku": sku, "name": f"Mahsulot {i}", "unit": "kg", "quantity": 40 * i, "reorder_point": 120,
                         "unit_cost": 10000 + i * 500, "annual_demand": 1200 + i * 100, "lead_time_days": 5,
                         "ordering_cost": 50000}
    history = []
    for sku in list(products)[:6]:
        for m in range(6):
            history.append({"sku": sku, "month": f"2026-{m + 6:02d}", "quantity": 80 + m * 10})
    log("using fallback sample snapshot")
    return {"version": 3, "products": products, "movements": [], "suppliers": {}, "orders": [], "vehicles": [],
            "shipments": [], "demand_history": history, "scenarios": [], "alert_state": {}}


SNAP = sample_from_tests() or fallback_sample()


def build(path, query):
    q = lambda k, d="": (query.get(k) or [d])[0]  # noqa: E731
    if path.endswith("/bootstrap"):
        return api.build_bootstrap(SNAP)
    if path.endswith("/dashboard"):
        return api.build_dashboard(SNAP)
    if path.endswith("/inventory"):
        return api.list_inventory(SNAP, search=q("search"), status=q("status", "all"), sort=q("sort", "name"),
                                  page=int(q("page", "1")), page_size=int(q("page_size", "10")))
    if "/inventory/" in path:
        return api.get_inventory_detail(SNAP, path.rsplit("/", 1)[1])
    if path.endswith("/analytics/demand"):
        return api.build_demand_analytics(SNAP, q("sku"))
    if path.endswith("/analytics/abc"):
        return api.build_abc_analysis(SNAP)
    if path.endswith("/analytics/eoq"):
        return api.build_eoq_analysis(SNAP)
    if path.endswith("/analytics/replenishment"):
        return api.build_replenishment(SNAP)
    if path.endswith("/procurement/orders"):
        return api.list_purchase_orders(SNAP, q("status", "all"), int(q("page", "1")), int(q("page_size", "10")))
    if path.endswith("/procurement/suppliers"):
        return api.list_suppliers(SNAP)
    if path.endswith("/logistics/shipments"):
        return api.list_shipments(SNAP, q("status", "all"), int(q("page", "1")), int(q("page_size", "10")))
    if path.endswith("/logistics/vehicles"):
        return api.list_vehicles(SNAP)
    return None


HTML = open("supply_chain_mini_app.html", encoding="utf-8").read()
CHARTS_JS = open("supply_chain_visible_charts.js", encoding="utf-8").read() if os.path.exists("supply_chain_visible_charts.js") else ""
STUB = """
window.Telegram={WebApp:{initData:"query_id=AA&user=%7B%22id%22%3A1%7D&auth_date=1&hash=x",initDataUnsafe:{user:{id:1,first_name:"Test"}},
platform:"android",version:"8.0",ready(){},expand(){},isVersionAtLeast(){return true;},onEvent(){},offEvent(){},
HapticFeedback:{notificationOccurred(){}},safeAreaInset:{top:0},contentSafeAreaInset:{top:0},requestFullscreen(){},exitFullscreen(){},
isFullscreen:false,showAlert(){},showConfirm(){},openLink(){},close(){}}};
"""
CALLS = []


def handle(route):
    request = route.request
    url = urlparse(request.url)
    if url.hostname != "sc.test":
        route.abort()
        return
    path = url.path
    if path in ("/supply-chain", "/supply-chain/"):
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=HTML)
    elif path == "/supply_chain_visible_charts.js":
        route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=CHARTS_JS)
    elif path == "/sc-api/v1/tenant/session":
        company = {"company_id": "11111111-1111-1111-1111-111111111111", "role": "owner", "status": "active",
                   "sc_companies": {"id": "11111111-1111-1111-1111-111111111111", "name": "Test korxona"}}
        body = {"data": {"companies": [company], "memberships": [company], "selected": company,
                         "session": {"token": "TOK", "expires_in": 600}}, "error": None}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    elif path == "/sc-api/v1/session":
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": {"token": "LEGACY"}}))
    elif path == "/sc-api/v1/reports/send":
        CALLS.append(("reports/send", request.post_data))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"data": {"sent": True, "filename": "probe.xlsx"}, "error": None}))
    elif path.startswith("/sc-api/"):
        try:
            result = build(path, parse_qs(url.query))
        except Exception as exc:  # noqa: BLE001
            log("API BUILDER FAILED", path, repr(exc)[:200])
            route.fulfill(status=500, content_type="application/json", body=json.dumps({"error": {"message": repr(exc)[:100]}}))
            return
        if result is None:
            route.fulfill(status=404, content_type="application/json", body=json.dumps({"error": {"message": "nf"}}))
        else:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(result))
    else:
        route.fulfill(status=404, body="nf")


def run(width, height, label):
    log(f"\n######## {label} {width}x{height} ########")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors, failed = [], []
        page.on("pageerror", lambda e: errors.append("PAGEERROR: " + str(e)[:300]))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text[:300]}") if m.type in ("error", "warning") else None)
        page.on("requestfailed", lambda r: failed.append(r.url[:120]))
        page.add_init_script(STUB)
        page.route("**/*", handle)
        page.goto("http://sc.test/supply-chain", wait_until="load")
        page.wait_for_timeout(2500)
        log("app-main hidden:", page.evaluate("document.getElementById('app-main') && document.getElementById('app-main').hidden"),
            "| connection:", page.evaluate("document.getElementById('connection').textContent"),
            "| notice:", page.evaluate("(function(){var n=document.getElementById('notice');return n&&!n.hidden?n.innerText.slice(0,160):''})()"))
        log("dashboard kpi text:", page.evaluate("document.getElementById('kpis').innerText.replace(/\\n+/g,' | ').slice(0,200)"))
        # ---- Analytics
        page.click("button[data-view='analytics']")
        page.wait_for_timeout(2500)
        stats = page.evaluate("""() => {
          const g = id => document.getElementById(id);
          const q = (s) => document.querySelectorAll(s).length;
          return {
            stockCount: g('stock-chart-count') && g('stock-chart-count').textContent,
            stockGroups: q('#stock-chart svg g'),
            abcDonutSvg: q('#abc-donut svg'), abcLegend: g('abc-legend') ? g('abc-legend').children.length : -1,
            capitalList: g('capital-list') ? g('capital-list').children.length : -1,
            forecastRows: q('#forecast-table tr'), eoqRows: q('#eoq-table tr'),
            liveGridExists: !!document.querySelector('.live-chart-grid'),
            liveStockBars: g('live-stock-bars') ? g('live-stock-bars').children.length : -1,
            liveXY: g('live-xy-scatter') ? g('live-xy-scatter').innerHTML.slice(0,80) : 'missing',
            liveDemand: g('live-demand-line') ? g('live-demand-line').innerText.slice(0,100) : 'missing',
            liveForecast: g('live-demand-bars') ? g('live-demand-bars').children.length : -1,
            notice: (function(){var n=g('notice');return n&&!n.hidden?n.innerText.slice(0,160):''})()
          };}""")
        log("ANALYTICS:", json.dumps(stats, ensure_ascii=False))
        page.screenshot(path=f"analysis/analytics_{label}.png", full_page=True)
        # ---- Reports
        page.click("button[data-view='reports']")
        page.wait_for_timeout(500)
        for button in ("export-inventory", "export-inventory-xlsx", "export-all-pdf"):
            try:
                page.click("#" + button)
                page.wait_for_timeout(900)
                log("REPORT", button, "->", page.evaluate("document.getElementById('report-status').textContent")[:150])
            except Exception as exc:  # noqa: BLE001
                log("REPORT", button, "click failed:", repr(exc)[:120])
        log("report API calls:", CALLS[-3:])
        log("JS errors/warnings:", errors[:12] or "none")
        log("failed requests:", failed[:8] or "none")
        browser.close()


try:
    run(420, 900, "mobile")
    run(1400, 900, "desktop")
except Exception:  # noqa: BLE001
    log("PROBE CRASHED:\n" + traceback.format_exc()[-1800:])

os.makedirs("analysis", exist_ok=True)
open("analysis/browser_probe.txt", "w", encoding="utf-8").write("\n".join(LINES))
print("\n".join(LINES))
