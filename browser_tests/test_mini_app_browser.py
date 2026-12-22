import json
import threading
import time
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class MiniAppBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(QuietHandler, directory=str(ROOT))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True, args=["--no-sandbox"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.server_thread.join(timeout=2)

    def setUp(self):
        self.api_calls = []
        self.import_history = []
        self.enable_retail_tenant = False
        self.retail_enabled = False
        self.retail_opening_applied = False
        self.retail_version = 1
        self.retail_products = []
        self.retail_sales = []
        self.context = self.browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
        self.context.add_init_script("""
            Object.defineProperty(window, "print", {
              configurable: true,
              value: () => { window.__printCalled = true; }
            });
            window.XLSX = {read(){throw new Error("XLSX parser stub reached");}, utils:{}};
        """)
        self.page = self.context.new_page()
        self.page.on("pageerror", lambda error: self.fail(f"Browser JavaScript error: {error}"))
        self.page.route("https://telegram.org/js/telegram-web-app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript",
            body="""window.Telegram={WebApp:{initData:"browser-test-init-data",
              initDataUnsafe:{user:{first_name:"QA"}},ready(){},expand(){}}};"""
        ))
        self.page.route("**/sc-api/v1/**", self._mock_api)

    def tearDown(self):
        self.context.close()

    def _mock_api(self, route):
        request = route.request
        parsed = urlparse(request.url)
        path = parsed.path
        query = parse_qs(parsed.query)
        self.api_calls.append((request.method, path, query, request.headers.get("authorization")))

        if path == "/sc-api/v1/session":
            route.fulfill(status=200, json={"data": {"token": "browser-test-token"}})
            return
        if path == "/sc-api/v1/tenant/session":
            if self.enable_retail_tenant:
                payload = json.loads(request.post_data or "{}")
                if payload.get("company_id"):
                    route.fulfill(status=200, json={"data": {
                        "companies": [{"company_id": "company-retail", "role": "owner",
                                       "sc_companies": {"name": "Retail Pilot"}}],
                        "selected": {"company_id": "company-retail", "role": "owner", "business_type": "retail_clothing"},
                        "session": {"token": "browser-test-token"}}})
                else:
                    route.fulfill(status=200, json={"data": {
                        "companies": [{"company_id": "company-retail", "role": "owner",
                                       "sc_companies": {"name": "Retail Pilot"}}],
                        "selected": None, "session": None}})
            else:
                route.fulfill(status=200, json={"data": {
                    "companies": [], "selected": None, "session": None}})
            return
        if request.headers.get("authorization") != "Bearer browser-test-token":
            route.fulfill(status=401, json={"error": {"message": "Unauthorized"}})
            return

        if path == "/sc-api/v1/retail/catalog" and request.method == "GET":
            route.fulfill(status=200, json={"data": {
                "business_profile": "retail_clothing" if self.retail_enabled else None,
                "profile_enabled": self.retail_enabled, "opening_inventory_applied": self.retail_opening_applied,
                "currency": "UZS", "items": self.retail_products, "count": len(self.retail_products),
                "recent_sales": self.retail_sales},
                "meta": {"data_version": self.retail_version}})
            return
        if request.method == "POST" and path.startswith("/sc-api/v1/retail/"):
            payload = json.loads(request.post_data or "{}")
            if path.endswith("/profile"):
                self.retail_enabled = bool(payload.get("enabled"))
                result = {"business_profile": "retail_clothing", "currency": "UZS"}
            elif path.endswith("/products"):
                variants = payload.get("variants") or [{
                    "sku": payload["sku"], "color": payload.get("color"), "size": payload.get("size")
                }]
                created = []
                for variant in variants:
                    row = {"sku": variant["sku"], "name": payload["name"],
                        "parent_sku": payload.get("parent_sku") or variant["sku"],
                        "variant_color": variant.get("color") or None,
                        "variant_size": str(variant.get("size") or "") or None,
                        "variant_label": " / ".join(x for x in (variant.get("color"), str(variant.get("size") or "")) if x),
                        "quantity": int(variant.get("quantity", 1)), "unit": "juft" if payload.get("unit") == "juft" else "dona",
                        "unit_cost": int(payload["unit_cost"]) if payload.get("unit_cost") else None,
                        "selling_price": int(payload["selling_price"]) if payload.get("selling_price") else None,
                        "reorder_point": 0}
                    self.retail_products.append(row);created.append(row)
                result = {"variant_count": len(created), "items": created}
            elif path.endswith("/opening-inventory"):
                for line in payload.get("lines", []):
                    next(x for x in self.retail_products if x["sku"] == line["sku"])["quantity"] = line["counted_quantity"]
                self.retail_opening_applied = True
                result = {"status": "applied"}
            elif path.endswith("/stock-in"):
                line = payload["lines"][0]
                item = next(x for x in self.retail_products if x["sku"] == line["sku"])
                item["quantity"] += line["quantity"]
                if line.get("unit_cost") not in (None, ""):
                    item["unit_cost"] = int(line["unit_cost"])
                result = {"received": [{"sku": line["sku"], "new_quantity": item["quantity"]}]}
            elif path.endswith("/sales"):
                line = payload["lines"][0]
                item = next(x for x in self.retail_products if x["sku"] == line["sku"])
                if line["quantity"] > item["quantity"]:
                    route.fulfill(status=400, json={"error": {"message": "Omborda yetarli emas"}});return
                item["quantity"] -= line["quantity"]
                sale_line = {"sale_line_id": "LINE-001", "sku": line["sku"],
                    "product_name": item["name"], "variant_color": item.get("variant_color") or "",
                    "variant_size": item.get("variant_size") or "", "quantity": line["quantity"],
                    "returned_quantity": 0, "returnable_quantity": line["quantity"],
                    "unit_price": line["unit_price"], "line_total": line["quantity"] * line["unit_price"]}
                sale = {"id": "SALE-001", "created_at": "2026-12-20T04:00:00+00:00",
                    "total": sale_line["line_total"] - payload.get("discount", 0), "currency": "UZS",
                    "lines": [sale_line]}
                self.retail_sales.insert(0, sale)
                result = {"id": "SALE-001", "total": sale["total"]}
            elif path.endswith("/returns"):
                sale = next(x for x in self.retail_sales if x["id"] == payload["sale_id"])
                line = next(x for x in sale["lines"] if x["sale_line_id"] == payload["lines"][0]["sale_line_id"])
                qty = payload["lines"][0]["quantity"]
                if qty > line["returnable_quantity"]:
                    route.fulfill(status=400, json={"error": {"message": "Qaytarish miqdori oshib ketdi"}});return
                line["returned_quantity"] += qty
                line["returnable_quantity"] -= qty
                if payload["condition"] == "resalable":
                    item = next(x for x in self.retail_products if x["sku"] == line["sku"])
                    item["quantity"] += qty
                result = {"id": "RETURN-001", "sale_id": sale["id"], "condition": payload["condition"]}
            else:
                route.fulfill(status=404, json={"error": {"message": "Unmocked retail route"}});return
            self.retail_version += 1
            route.fulfill(status=201, json={"data": result,
                "meta": {"request_id": "retail-test", "data_version": self.retail_version}, "error": None})
            return

        if request.method == "POST" and path == "/sc-api/v1/inventory/import":
            self.import_payload = json.loads(request.post_data or "{}")
            time.sleep(0.25)
            route.fulfill(status=200, json={"data": {"version": 2, "replayed": False,
                "result": {"processed": len(self.import_payload.get("rows", [])), "created": 2,
                           "updated": 0, "unchanged": 0, "unchanged_quantity": 0}}})
            return
        if path == "/sc-api/v1/bootstrap":
            data = {"data_version": 1, "recent_imports": self.import_history}
        elif path == "/sc-api/v1/dashboard":
            data = {"kpis": {"product_count": 2, "total_units": 15, "inventory_value": 1500,
                "low_stock_count": 1, "open_order_count": 1, "active_shipment_count": 1,
                "unknown_stock_count": 0}}
        elif path == "/sc-api/v1/inventory":
            items = [
                {"sku": "SKU-001", "name": "Test Product", "quantity": 5, "unit": "pcs",
                 "reorder_point": 10, "unit_cost": 100, "annual_demand": 120},
                {"sku": "SKU-002", "name": "Healthy Product", "quantity": 10, "unit": "pcs",
                 "reorder_point": 3, "unit_cost": 200, "annual_demand": 240},
            ]
            search = query.get("search", [""])[0].lower()
            if search:
                items = [item for item in items if search in item["sku"].lower() or search in item["name"].lower()]
            data = {"items": items, "pagination": {"page": 1, "pages": 1, "total": len(items)}}
        elif path.startswith("/sc-api/v1/inventory/"):
            data = {"item": {"sku": "SKU-001", "name": "Test Product", "quantity": 5, "unit": "pcs",
                    "reorder_point": 10, "unit_cost": 100, "annual_demand": 120, "updated_at": "2026-11-26"},
                "recent_movements": [{"type": "in", "quantity": 5, "created_at": "2026-11-25", "note": "Initial stock"}],
                "demand_history": [{"month": "2026-10", "quantity": 8}]}
        elif path == "/sc-api/v1/analytics/summary":
            data = {
                "finance": {"summary": {"total_inventory_value": 1500, "unpriced_product_count": 0,
                    "slow_moving_count": 0, "slow_moving_value": 0, "dead_stock_candidate_count": 0,
                    "dead_stock_candidate_value": 0, "annual_holding_cost": 300,
                    "holding_cost_assumed_count": 2}, "items": []},
                "demand": {"items": [{"sku": "SKU-001", "name": "Test Product", "history_months": 3,
                    "forecast_next_month": 10, "unit": "pcs", "days_of_stock_cover": 15, "forecast_status": "available"}]},
                "abc": {"groups": {key: {"product_count": 1, "share_percent": share} for key, share in
                    (("A", 80), ("B", 15), ("C", 5))},
                    "items": [{"sku": "SKU-001", "name": "Test Product", "category": "A", "share_percent": 80}]},
                "eoq": {"items": [{"sku": "SKU-001", "name": "Test Product", "eoq": 12,
                    "orders_per_year": 10, "holding_cost_assumed": True, "status": "available"}]},
                "replenishment": {"items": [{"sku": "SKU-001", "name": "Test Product", "quantity": 5,
                    "open_order_quantity": 0, "status": "low", "suggested_order_quantity": 8}]},
            }
        elif path == "/sc-api/v1/analytics/replenishment":
            data = {"items": [{"sku": "SKU-001", "name": "Test Product", "quantity": 5,
                "open_order_quantity": 0, "status": "low", "suggested_order_quantity": 8}]}
        elif path == "/sc-api/v1/procurement/orders":
            data = {"items": [{"id": "PO-001", "product_name": "Test Product", "supplier_name": "Supplier A",
                "quantity": 10, "expected_date": "2026-12-01", "status": "ordered"}],
                "pagination": {"page": 1, "pages": 1, "total": 1}}
        elif path == "/sc-api/v1/procurement/suppliers":
            data = {"items": [{"id": "SUP-001", "name": "Supplier A", "lead_time_days": 4, "rating": 4.5}]}
        elif path == "/sc-api/v1/logistics/shipments":
            data = {"items": [{"id": "SH-001", "product_name": "Test Product", "quantity": 2,
                "destination": "Samarkand", "vehicle_name": "Van", "distance_km": 10,
                "estimated_cost": 100, "status": "planned"}],
                "pagination": {"page": 1, "pages": 1, "total": 1}}
        elif path == "/sc-api/v1/logistics/vehicles":
            data = {"items": [{"id": "V-001", "name": "Van", "capacity": 100, "cost_per_km": 10}]}
        else:
            route.fulfill(status=404, json={"error": {"message": f"Unmocked API route: {path}"}})
            return
        route.fulfill(status=200, json={"data": data})

    def _navigate(self, label):
        button = self.page.get_by_role("button", name=label, exact=True)
        if button.count() and button.is_visible():
            button.click()
            return
        self.page.locator("#more-nav").click()
        self.page.locator("#more-menu").get_by_role("button", name=label, exact=True).click()

    def _open_app(self):
        self.page.goto(self.base_url + "/supply_chain_mini_app.html", wait_until="load")
        self.page.locator("#connection").filter(has_text="Ulangan").wait_for(timeout=10000)
        self.page.locator("#kpis .kpi-value").first.wait_for()
        self.page.locator("#kpis .kpi-value").filter(has_not_text="—").first.wait_for(timeout=10000)

    def test_retail_profile_product_opening_stock_and_sale_on_mobile(self):
        self.enable_retail_tenant = True
        self.page.goto(self.base_url + "/supply_chain_mini_app.html", wait_until="load")
        self.page.locator("#retail-nav:not([hidden])").wait_for(timeout=10000)
        self.page.get_by_role("button", name="Retail", exact=True).click()
        self.page.get_by_role("button", name="Retail modulini yoqish").click()
        self.page.locator("#retail-workspace:not([hidden])").wait_for()
        self.page.locator("[data-retail-tab='warehouse']").click()
        self.page.locator("[data-retail-section='warehouse']:not([hidden])").first.wait_for()

        self.page.locator("#retail-name").fill("Ayollar ko‘ylagi")
        self.page.locator("#retail-color-presets [data-color='Qora']").click()
        self.page.locator("#retail-size-presets [data-sizes='42,44,46,48,50']").click()
        self.page.locator("#retail-size-chips").get_by_role("button", name="42 ni olib tashlash").click() if self.page.locator("#retail-size-chips").get_by_role("button", name="× 42").count() else None
        self.page.locator("#retail-size-chips").get_by_role("button", name="46 ni olib tashlash").click() if self.page.locator("#retail-size-chips").get_by_role("button", name="× 46").count() else None
        self.page.locator("#retail-size-chips").get_by_role("button", name="48 ni olib tashlash").click() if self.page.locator("#retail-size-chips").get_by_role("button", name="× 48").count() else None
        self.page.locator("#retail-size-chips").get_by_role("button", name="50 ni olib tashlash").click() if self.page.locator("#retail-size-chips").get_by_role("button", name="× 50").count() else None
        self.page.locator("#retail-cost").fill("80000")
        self.page.locator("#retail-price").fill("120000")
        self.page.get_by_role("button", name="Mahsulotni saqlash").click()
        self.page.wait_for_function("() => document.querySelector('#retail-product-status').textContent.includes('ta variant va boshlang‘ich qoldiq saqlandi') || document.querySelector('#retail-product-status').textContent.includes('Mahsulot saqlanmadi')", timeout=15000)
        self.assertIn("ta variant va boshlang‘ich qoldiq saqlandi", self.page.locator("#retail-product-status").inner_text())
        self.page.locator("[data-retail-tab='overview']").click()
        self.page.locator("[data-retail-section='overview']:not([hidden])").wait_for()
        self.page.locator("#retail-products-list .retail-group").filter(has_text="Ayollar ko‘ylagi").wait_for()
        sku = self.retail_products[0]["sku"]
        self.page.locator("[data-retail-tab='warehouse']").click()
        self.page.locator("[data-retail-section='warehouse']:not([hidden])").first.wait_for()
        self.assertTrue(self.page.locator("[data-retail-section='warehouse']").first.is_visible())
        self.assertFalse(self.page.locator("[data-retail-section='sales']").is_visible())
        self.assertEqual(self.retail_products[0]["quantity"], 1)

        self.page.get_by_role("button", name="Kirim", exact=True).click()
        self.page.locator("[data-retail-section='incoming']:not([hidden])").wait_for()
        self.page.locator("#retail-stock-sku").select_option(sku)
        self.page.locator("#retail-stock-qty").fill("2")
        self.page.locator("#retail-stock-cost").fill("100000")
        self.page.get_by_role("button", name="Kirimni saqlash").click()
        self.page.get_by_text("Kirim saqlandi.", exact=False).wait_for()
        self.assertEqual(self.retail_products[0]["quantity"], 3)

        self.page.get_by_role("button", name="Savdo", exact=True).click()
        self.page.locator("[data-retail-section='sales']:not([hidden])").wait_for()
        self.page.locator("#retail-sale-sku").select_option(sku)
        self.page.locator("#retail-sale-qty").fill("2")
        self.page.get_by_role("button", name="Savatga qo‘shish").click()
        self.page.get_by_text("Mahsulot savatga qo‘shildi.").wait_for()
        self.page.get_by_role("button", name="Sotuvni tasdiqlash").click()
        self.page.get_by_text("Sotuv saqlandi:", exact=False).wait_for()
        self.assertEqual(self.retail_products[0]["quantity"], 1)
        self.assertTrue(any(method == "POST" and path == "/sc-api/v1/retail/sales"
                            for method, path, _query, _auth in self.api_calls))
        self.page.get_by_role("button", name="Qaytarish", exact=True).click()
        self.page.locator("[data-retail-section='outgoing']:not([hidden])").wait_for()
        self.page.locator("#retail-return-sale").select_option("SALE-001")
        self.page.locator("#retail-return-line").select_option("LINE-001")
        self.page.locator("#retail-return-qty").fill("1")
        self.page.get_by_role("button", name="Qaytarishni tasdiqlash").click()
        self.page.get_by_text("Qaytarish qayd qilindi.", exact=False).wait_for()
        self.assertEqual(self.retail_products[0]["quantity"], 2)
        self.assertEqual(self.page.locator("#retail-products-list .retail-variant-row").count(), 5)

    def test_retail_variant_matrix_custom_values_and_copy_previous(self):
        self.enable_retail_tenant = True
        self.page.goto(self.base_url + "/supply_chain_mini_app.html", wait_until="load")
        self.page.locator("#retail-nav:not([hidden])").wait_for(timeout=10000)
        self.page.get_by_role("button", name="Retail", exact=True).click()
        self.page.get_by_role("button", name="Retail modulini yoqish").click()
        self.page.locator("#retail-workspace:not([hidden])").wait_for()
        self.page.locator("[data-retail-tab='warehouse']").click()
        self.page.locator("[data-retail-section='warehouse']:not([hidden])").first.wait_for()
        self.assertTrue(self.page.locator("#retail-smart-input").evaluate("(node) => node.closest('details') !== null"))
        self.assertEqual(self.page.locator("#retail-product-name-label").count(), 0)
        self.assertTrue(self.page.locator(".retail-product-name-label").is_visible())

        self.page.locator("#retail-name").fill("Kundalik ko‘ylak")
        for value in ("Qora", "Oq"):
            self.page.locator(f"#retail-color-presets [data-color='{value}']").click()
        self.page.locator("#retail-size-presets [data-sizes='S,M,L,XL']").click()
        self.page.locator("#retail-size-chips").get_by_role("button", name="XL ni olib tashlash").click()
        self.assertIn("2 rang × 3 razmer · 6 variant", self.page.locator("#retail-matrix-summary").inner_text())
        self.page.locator("#retail-cost").fill("80000")
        self.page.locator("#retail-price").fill("120000")
        self.page.get_by_role("button", name="Mahsulotni saqlash").click()
        self.page.wait_for_function("() => document.querySelector('#retail-product-status').textContent.includes('ta variant va boshlang‘ich qoldiq saqlandi') || document.querySelector('#retail-product-status').textContent.includes('Mahsulot saqlanmadi')", timeout=15000)
        self.assertIn("ta variant va boshlang‘ich qoldiq saqlandi", self.page.locator("#retail-product-status").inner_text())
        self.assertEqual(len(self.retail_products), 6, self.page.locator("#retail-product-status").inner_text())
        self.assertEqual([x["quantity"] for x in self.retail_products], [1] * 6)
        self.assertEqual(
            [(x["variant_color"], x["variant_size"]) for x in self.retail_products],
            [("Qora", "S"), ("Qora", "M"), ("Qora", "L"),
             ("Oq", "S"), ("Oq", "M"), ("Oq", "L")]
        )

        self.page.locator("[data-retail-warehouse-mode='count']").click()
        self.assertTrue(self.page.locator("body").evaluate("(node) => node.classList.contains('retail-warehouse-focused')"))
        self.assertFalse(self.page.locator("#retail-profile-card").is_visible())
        groups = self.page.locator("#retail-cycle-list .retail-count-group")
        self.assertEqual(groups.count(), 1)
        groups.first.locator("summary").click()
        self.assertEqual(groups.first.locator(".retail-count-color-row").count(), 2)
        self.assertEqual(groups.first.locator("input[data-sku]").count(), 6)
        self.assertEqual(groups.first.locator(".retail-count-size").count(), 6)

        self.page.locator("[data-retail-warehouse-mode='product']").click()
        self.page.locator("#retail-name").fill("Yangi model")
        self.page.locator("#retail-recent-products button").first.click()
        self.assertIn("Mahsulot shabloni nusxalandi. Sonlarni tekshirib saqlang.",
                      self.page.locator("#retail-product-status").inner_text())
        self.assertEqual(self.page.locator("#retail-color-chips .retail-chip").count(), 2)
        self.assertEqual(self.page.locator("#retail-size-chips .retail-chip").count(), 3)
        self.assertIn("2 rang × 3 razmer · 6 variant",
                      self.page.locator("#retail-matrix-summary").inner_text())

    def test_dashboard_auth_inventory_detail_and_responsive_layout(self):
        self._open_app()
        self.assertEqual(self.page.locator("#welcome").inner_text(), "Xush kelibsiz, QA")
        self.assertEqual(self.page.locator("#kpis .kpi-value").first.inner_text(), "2")

        self.page.get_by_role("button", name="Ombor").click()
        self.page.locator("#inventory-mobile .product-card").first.wait_for()
        self.assertEqual(self.page.locator("#inventory-mobile .product-card").count(), 2)
        self.assertEqual(self.page.locator("#inventory-view .table-wrap").first.evaluate("(e)=>getComputedStyle(e).display"), "none")
        self.page.locator("#inventory-mobile .product-card").first.click()
        self.page.locator("#inventory-detail:not([hidden])").wait_for()
        self.page.locator("#detail-name").filter(has_text="Test Product").wait_for(timeout=10000)
        self.assertIn("Test Product", self.page.locator("#detail-name").inner_text())
        self.assertIn("Initial stock", self.page.locator("#detail-movements").inner_text())

        self.page.set_viewport_size({"width": 1280, "height": 900})
        self.assertEqual(self.page.locator("#inventory-view .table-wrap").first.evaluate("(e)=>getComputedStyle(e).display"), "block")
        self.assertEqual(self.page.locator("#inventory-mobile").evaluate("(e)=>getComputedStyle(e).display"), "none")
        self.assertTrue(all(method == "GET" or path in ("/sc-api/v1/session", "/sc-api/v1/tenant/session")
                            for method, path, _query, _auth in self.api_calls))

    def test_mobile_bottom_sheet_and_dark_mode_contrast(self):
        self._open_app()
        more = self.page.locator("#more-nav")
        more.click()
        self.page.locator("#more-menu:not([hidden])").wait_for()
        self.assertEqual(more.get_attribute("aria-expanded"), "true")
        self.page.locator("#more-menu").get_by_role("button", name="Logistika", exact=True).click()
        self.page.locator("#logistics-view").wait_for()
        self.assertEqual(more.get_attribute("aria-expanded"), "false")
        self.page.evaluate("""() => {
          document.documentElement.classList.add("tg-dark");
          document.querySelector("#ai-view .retry")?.dispatchEvent(new Event("noop"));
        }""")
        self._navigate("Analytics")
        self.assertIn("rgb(21, 35, 55)", self.page.locator("#analytics-view .card").first.evaluate("(e)=>getComputedStyle(e).backgroundColor"))
        self.assertEqual(self.page.locator("#analytics-view .retry").first.evaluate("(e)=>getComputedStyle(e).color"), "rgb(255, 255, 255)")
        self.assertEqual(self.page.locator("#analytics-view .retry").first.evaluate("(e)=>getComputedStyle(e).backgroundColor"), "rgb(37, 99, 235)")

    def test_navigation_analytics_procurement_and_logistics_render(self):
        self._open_app()
        for label, section in [
            ("Analytics", "#analytics-view"),
            ("Xarid", "#procurement-view"),
            ("Logistika", "#logistics-view"),
        ]:
            self._navigate(label)
            self.page.locator(section).wait_for()
        self.page.wait_for_function(
            "() => document.querySelector('#forecast-table')?.textContent.includes('Test Product')"
        )
        self.page.wait_for_function(
            "() => document.querySelector('#orders-table')?.textContent.includes('Supplier A')"
        )
        self.page.wait_for_function(
            "() => document.querySelector('#shipments-table')?.textContent.includes('Samarkand')"
        )
        self.assertIn("Test Product", self.page.locator("#forecast-table").inner_text())
        self.assertIn("Supplier A", self.page.locator("#orders-table").inner_text())
        self.assertIn("Samarkand", self.page.locator("#shipments-table").inner_text())

    def test_local_csv_preview_and_invalid_xlsx_archive_guard(self):
        self._open_app()
        sheetjs = self.page.locator('script[src*="xlsx.full.min.js"]')
        self.assertTrue((sheetjs.get_attribute("integrity") or "").startswith("sha384-"))
        csp = self.page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content") or ""
        self.assertNotIn("unsafe-eval", csp)
        self._navigate("Excel Workspace")
        self.page.get_by_text("Hozircha import tarixi yo‘q.").wait_for()
        csv_bytes = b"SKU,Product,Quantity,Unit,Unit Cost,Reorder Point\nSKU-100,Local Item,7,kg,12,3\nSKU-101,Second Item,4,pcs,5,2\n"
        self.page.locator("#excel-file").set_input_files({
            "name": "sample.csv", "mimeType": "text/csv", "buffer": csv_bytes
        })
        self.page.locator("#excel-rows").filter(has_text="2").wait_for(timeout=10000)
        self.assertEqual(self.page.locator("#excel-valid").inner_text(), "2")
        self.assertIn("Local Item", self.page.locator("#excel-preview").inner_text())
        self.assertFalse(any(method != "GET" and path not in ("/sc-api/v1/session", "/sc-api/v1/tenant/session")
                            for method, path, _query, _auth in self.api_calls))

        self.page.locator("#excel-file").set_input_files({
            "name": "broken.xlsx",
            "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "buffer": b"not-a-zip-archive"
        })
        self.page.get_by_text("to‘g‘ri ZIP/XLSX arxiv emas").wait_for()
        self.assertFalse(any(path == "/sc-api/v1/imports" for _method, path, _query, _auth in self.api_calls))

    def test_excel_import_requires_explicit_confirmation_and_posts_preview_version(self):
        self._open_app()
        self._navigate("Excel Workspace")
        csv_bytes = b"SKU,Product,Quantity,Unit,Unit Cost,Reorder Point\nSKU-100,Local Item,7,kg,12,3\nSKU-101,Second Item,4,pcs,5,2\n"
        self.page.locator("#excel-file").set_input_files({
            "name": "inventory.csv", "mimeType": "text/csv", "buffer": csv_bytes
        })
        self.page.locator("#excel-diff").filter(has_text="Yangi SKU").wait_for(timeout=10000)
        confirm = self.page.locator("#excel-import-confirm")
        self.assertTrue(confirm.is_disabled())
        self.assertFalse(any(method == "POST" and path == "/sc-api/v1/inventory/import"
                             for method, path, _query, _auth in self.api_calls))

        self.page.locator("#excel-confirm-check").check()
        self.assertTrue(confirm.is_enabled())
        confirm.click()
        self.assertTrue(self.page.locator("#excel-file").is_disabled())
        self.assertTrue(self.page.locator("#excel-reset").is_disabled())
        self.page.locator("#excel-import-status").filter(has_text="Saqlandi").wait_for(timeout=10000)
        self.page.locator("#excel-file:not([disabled])").wait_for(timeout=10000)
        self.page.locator("#excel-reset:not([disabled])").wait_for(timeout=10000)
        self.assertFalse(self.page.locator("#excel-file").is_disabled())
        self.assertFalse(self.page.locator("#excel-reset").is_disabled())
        self.assertEqual(self.import_payload["expected_version"], 1)
        self.assertEqual(len(self.import_payload["rows"]), 2)
        self.assertEqual(self.import_payload["rows"][0]["sku"], "SKU-100")
        self.assertEqual(self.import_payload["rows"][0]["unit_cost"], 12)
        self.assertEqual(self.import_payload["rows"][0]["unit"], "kg")
        self.assertEqual(self.import_payload["source_name"], "inventory.csv")
        self.assertEqual(self.import_payload["source_sheet"], "")
        self.assertIn("o‘zgarishsiz 0", self.page.locator("#excel-import-status").text_content())
        self.assertTrue(any(method == "POST" and path == "/sc-api/v1/inventory/import"
                            for method, path, _query, _auth in self.api_calls))

    def test_excel_workspace_displays_recent_import_history(self):
        self.import_history = [{
            "file_name": "stock.xlsx", "sheet": "Warehouse", "created_at": "2026-11-26",
            "processed": 3, "created": 1, "updated": 1, "unchanged": 1,
        }]
        self._open_app()
        self._navigate("Excel Workspace")
        history = self.page.locator("#excel-history")
        self.page.locator("#excel-history").filter(has_text="stock.xlsx").wait_for(timeout=10000)
        self.assertIn("stock.xlsx", history.inner_text())
        self.assertIn("Warehouse", history.inner_text())
        self.assertIn("1 yangi", history.inner_text())
        self.assertIn("1 yangilandi", history.inner_text())
        self.assertIn("1 o‘zgarishsiz", history.inner_text())

    def test_csv_export_and_print_preview_use_local_fallback(self):
        self._open_app()
        self._navigate("Hisobotlar")
        with self.page.expect_download() as download_info:
            self.page.locator("#export-inventory").click()
        download = download_info.value
        self.assertEqual(download.suggested_filename, "supply-chain-inventory.csv")

        self.page.locator("#export-inventory-pdf").click()
        self.page.locator("#report-status").filter(has_text="Chop etish oynasi ochiladi").wait_for(timeout=10000)
        self.assertTrue(self.page.evaluate("window.__printCalled === true"))
        self.assertIn("Ombor hisoboti", self.page.locator("#print-title").inner_text())
        self.assertIn("SKU-001", self.page.locator("#print-body").inner_text())
        self.assertTrue(all(
            method == "GET" or path in ("/sc-api/v1/session", "/sc-api/v1/tenant/session", "/sc-api/v1/reports/send")
            for method, path, _query, _auth in self.api_calls
        ))
        self.assertTrue(any(method == "POST" and path == "/sc-api/v1/reports/send"
                            for method, path, _query, _auth in self.api_calls))


if __name__ == "__main__":
    unittest.main()