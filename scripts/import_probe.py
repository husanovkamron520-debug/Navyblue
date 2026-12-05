"""Run the Mini App Excel import flow in headless Chromium with differently formatted .xlsx files."""
import json
import os
import re
import sys
import traceback
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.getcwd())
import supply_chain_api as api  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

LINES = []


def log(*parts):
    LINES.append(" ".join(str(p) for p in parts))


def snapshot():
    products = {}
    for i in range(1, 9):
        sku = f"P-{i:03d}"
        products[sku] = {"sku": sku, "name": f"Mahsulot {i}", "unit": "kg", "quantity": 100 * i, "reorder_point": 120,
                         "unit_cost": 13500 + i * 1000, "annual_demand": 1200, "lead_time_days": 5}
    return {"version": 4, "products": products, "movements": [], "suppliers": {}, "orders": [], "vehicles": [],
            "shipments": [], "demand_history": [], "scenarios": [], "alert_state": {}}


SNAP = snapshot()
os.makedirs("analysis/files", exist_ok=True)


def make_file(name, price_fmt=None, price_as_text=None, scale=1.0):
    wb = Workbook()
    ws = wb.active
    ws.title = "Mahsulotlar"
    ws.append(["SKU", "Nomi", "Miqdor", "Birlik", "Birlik narxi"])
    for sku, p in SNAP["products"].items():
        price = p["unit_cost"] * scale
        value = price
        if price_as_text:
            value = price_as_text(price)
        ws.append([sku, p["name"], p["quantity"], p["unit"], value])
    if price_fmt:
        for row in ws.iter_rows(min_row=2, min_col=5, max_col=5):
            for cell in row:
                cell.number_format = price_fmt
    path = f"analysis/files/{name}.xlsx"
    wb.save(path)
    return path


FILES = {
    "A_general_numbers": make_file("A_general_numbers"),
    "B_format_#,##0": make_file("B_comma_thousands", "#,##0"),
    "C_text_'13 500'": make_file("C_text_space", None, lambda v: f"{int(v):,}".replace(",", " ")),
    "D_text_'13,500'": make_file("D_text_comma", None, lambda v: f"{int(v):,}"),
    "E_prices_in_thousands(13.5)": make_file("E_thousands", None, None, 0.001),
}


def build(path, query):
    q = lambda k, d="": (query.get(k) or [d])[0]  # noqa: E731
    if path.endswith("/bootstrap"):
        return api.build_bootstrap(SNAP)
    if path.endswith("/dashboard"):
        return api.build_dashboard(SNAP)
    if path.endswith("/inventory"):
        return api.list_inventory(SNAP, search=q("search"), status=q("status", "all"), sort=q("sort", "name"),
                                  page=int(q("page", "1")), page_size=int(q("page_size", "10")))
    return None


HTML = open("supply_chain_mini_app.html", encoding="utf-8").read()
CHARTS_JS = open("supply_chain_visible_charts.js", encoding="utf-8").read() if os.path.exists("supply_chain_visible_charts.js") else ""
STUB = """
window.Telegram={WebApp:{initData:"query_id=AA&user=%7B%22id%22%3A1%7D&auth_date=1&hash=x",initDataUnsafe:{user:{id:1,first_name:"Test"}},
platform:"android",version:"8.0",ready(){},expand(){},isVersionAtLeast(){return true;},onEvent(){},offEvent(){},
HapticFeedback:{notificationOccurred(){}},safeAreaInset:{top:0},contentSafeAreaInset:{top:0},requestFullscreen(){},exitFullscreen(){},
isFullscreen:false,showAlert(){},showConfirm(){},openLink(){},close(){}}};
"""
IMPORTS = []
ROLE = os.environ.get("PROBE_ROLE", "warehouse")


def handle(route):
    request = route.request
    url = urlparse(request.url)
    if url.hostname == "cdn.sheetjs.com":
        route.continue_()
        return
    if url.hostname != "sc.test":
        route.abort()
        return
    path = url.path
    if path in ("/supply-chain", "/supply-chain/"):
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=HTML)
    elif path == "/supply_chain_visible_charts.js":
        route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=CHARTS_JS)
    elif path == "/sc-api/v1/tenant/session":
        company = {"company_id": "11111111-1111-1111-1111-111111111111", "role": ROLE, "status": "active",
                   "sc_companies": {"id": "11111111-1111-1111-1111-111111111111", "name": "Test korxona"}}
        body = {"data": {"companies": [company], "memberships": [company], "selected": company,
                         "session": {"token": "TOK", "expires_in": 600}}, "error": None}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    elif path == "/sc-api/v1/inventory/import":
        payload = json.loads(request.post_data or "{}")
        IMPORTS.append(payload)
        rows = payload.get("rows", [])
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"data": {"result": {"processed": len(rows), "created": 0, "updated": len(rows), "unchanged": 0}, "version": 9}, "error": None}))
    elif path.startswith("/sc-api/v1/procurement") or path.startswith("/sc-api/v1/logistics"):
        route.fulfill(status=403, content_type="application/json", body=json.dumps({"error": {"message": "Bu amal uchun ruxsat berilmagan."}}))
    elif path.startswith("/sc-api/"):
        try:
            result = build(path, parse_qs(url.query))
        except Exception as exc:  # noqa: BLE001
            route.fulfill(status=500, content_type="application/json", body=json.dumps({"error": {"message": repr(exc)[:100]}}))
            return
        if result is None:
            route.fulfill(status=404, content_type="application/json", body=json.dumps({"error": {"message": "nf"}}))
        else:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(result))
    else:
        route.fulfill(status=404, body="nf")


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for label, path in FILES.items():
            IMPORTS.clear()
            page = browser.new_page(viewport={"width": 420, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append("PAGEERROR: " + str(e)[:200]))
            page.add_init_script(STUB)
            page.route("**/*", handle)
            page.goto("http://sc.test/supply-chain", wait_until="load")
            page.wait_for_timeout(2000)
            page.click("button[data-view='excel']")
            page.wait_for_timeout(500)
            page.set_input_files("#excel-file", path)
            page.wait_for_timeout(3500)
            info = page.evaluate("""() => ({
                rows: document.getElementById('excel-rows').textContent,
                valid: document.getElementById('excel-valid').textContent,
                errs: document.getElementById('excel-errors').textContent,
                diff: document.getElementById('excel-diff').innerText.replace(/\\n+/g,' | ').slice(0,260),
                confirmDisabled: document.getElementById('excel-import-confirm').disabled,
                fileDisabled: document.getElementById('excel-file').disabled,
                status: document.getElementById('excel-import-status').textContent.slice(0,140)})""")
            log(f"\n=== {label} (role={ROLE}) ===")
            log("preview:", json.dumps(info, ensure_ascii=False))
            try:
                page.check("#excel-confirm-check", timeout=2000)
                page.wait_for_timeout(300)
                log("button disabled after tick:", page.evaluate("document.getElementById('excel-import-confirm').disabled"))
                page.click("#excel-import-confirm", timeout=2000)
                page.wait_for_timeout(1500)
                log("status after confirm:", page.evaluate("document.getElementById('excel-import-status').textContent")[:200])
                sent = IMPORTS[-1]["rows"] if IMPORTS else None
                log("rows sent to server:", len(sent) if sent else 0, "| first prices:", [r.get("unit_cost") for r in (sent or [])[:3]])
            except Exception as exc:  # noqa: BLE001
                log("confirm step failed:", repr(exc)[:160])
            log("page errors:", errors[:5] or "none")
            page.close()
        browser.close()


try:
    run()
except Exception:  # noqa: BLE001
    log("PROBE CRASHED:\n" + traceback.format_exc()[-1500:])

os.makedirs("analysis", exist_ok=True)
open("analysis/import_probe.txt", "w", encoding="utf-8").write("\n".join(LINES))
print("\n".join(LINES))
