import json
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class RetailClothingMobileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(QuietHandler, directory=str(ROOT))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True, args=["--no-sandbox"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        self.profile_enabled = False
        self.opening_applied = False
        self.version = 1
        self.products = []
        self.sales = []
        self.context = self.browser.new_context(viewport={"width": 390, "height": 844})
        self.page = self.context.new_page()
        self.page.on("pageerror", lambda error: self.fail(f"Retail app JS error: {error}"))
        self.page.route("https://telegram.org/js/telegram-web-app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript",
            body="""window.Telegram={WebApp:{initData:"retail-test-init",
              ready(){},expand(){}}};"""
        ))
        self.page.route("**/sc-api/v1/tenant/session", self._tenant_api)
        self.page.route("**/retail-api/v1/**", self._retail_api)

    def tearDown(self):
        self.context.close()

    def _tenant_api(self, route):
        payload = json.loads(route.request.post_data or "{}")
        if payload.get("company_id"):
            data = {"companies": [{"company_id": "company-1", "role": "owner",
                                   "sc_companies": {"name": "Retail Test"}}],
                    "selected": {"company_id": "company-1", "role": "owner"},
                    "session": {"token": "retail-test-token"}}
        else:
            data = {"companies": [{"company_id": "company-1", "role": "owner",
                                   "sc_companies": {"name": "Retail Test"}}],
                    "selected": None, "session": None}
        route.fulfill(status=200, json={"data": data})

    def _catalog(self):
        return {"business_profile": "retail_clothing" if self.profile_enabled else None,
                "profile_enabled": self.profile_enabled,
                "opening_inventory_applied": self.opening_applied,
                "currency": "UZS", "version": self.version,
                "items": self.products, "count": len(self.products),
                "recent_sales": self.sales}

    def _retail_api(self, route):
        request = route.request
        path = urlparse(request.url).path
        if request.headers.get("authorization") != "Bearer retail-test-token":
            route.fulfill(status=401, json={"error": {"message": "Unauthorized"}})
            return
        if request.method == "GET" and path == "/retail-api/v1/catalog":
            route.fulfill(status=200, json={"data": self._catalog()})
            return
        body = json.loads(request.post_data or "{}")
        payload = body.get("payload", {})
        if path == "/retail-api/v1/profile":
            self.profile_enabled = bool(payload.get("enabled"))
        elif path == "/retail-api/v1/products":
            self.products.append({
                "sku": payload["sku"], "name": payload["name"],
                "parent_sku": payload["parent_sku"],
                "variant_color": payload.get("variant_color"),
                "variant_size": payload.get("variant_size"),
                "variant_label": " / ".join(x for x in
                    (payload.get("variant_color"), payload.get("variant_size")) if x),
                "quantity": 0, "unit": payload.get("unit", "dona"),
                "unit_cost": int(payload["unit_cost"]) if payload.get("unit_cost") else None,
                "selling_price": int(payload["selling_price"]) if payload.get("selling_price") else None,
                "reorder_point": 0,
            })
        elif path == "/retail-api/v1/opening-inventory":
            for line in payload.get("lines", []):
                next(p for p in self.products if p["sku"] == line["sku"])["quantity"] = line["counted_quantity"]
            self.opening_applied = True
        elif path == "/retail-api/v1/sales":
            line = payload["lines"][0]
            product = next(p for p in self.products if p["sku"] == line["sku"])
            if line["quantity"] > product["quantity"]:
                route.fulfill(status=400, json={"error": {"message": "Omborda yetarli emas"}})
                return
            product["quantity"] -= line["quantity"]
            self.sales.insert(0, {"id": body["operation_id"], "created_at": "2026-12-20T08:00:00+00:00",
                                  "total": line["quantity"] * line["unit_price"], "lines": [{
                                      "product_name": product["name"], "variant_color": product["variant_color"] or "",
                                      "variant_size": product["variant_size"] or "", "quantity": line["quantity"]}]})
        elif path == "/retail-api/v1/receipts":
            line = payload["lines"][0]
            product = next(p for p in self.products if p["sku"] == line["sku"])
            product["quantity"] += line["quantity"]
        else:
            route.fulfill(status=404, json={"error": {"message": "Not found"}})
            return
        self.version += 1
        route.fulfill(status=201, json={"data": {"result": {}, "version": self.version, "replayed": False}})

    def test_phone_workflow_profile_product_opening_sale_and_receipt(self):
        self.page.goto(self.base_url + "/retail_clothing_mini_app.html")
        self.page.get_by_role("button", name="Retail Clothing profilini yoqish").wait_for(state="visible")
        self.page.get_by_role("button", name="Profilni yoqish").click()
        self.page.get_by_role("heading", name="Mahsulotlar").wait_for(state="visible")

        self.page.locator("#p-name").fill("Ayollar ko‘ylagi")
        self.page.locator("#p-base").fill("K-001")
        self.page.locator("#p-color").fill("Qora")
        self.page.locator("#p-size").fill("44")
        self.page.locator("#p-price").fill("150000")
        self.page.get_by_role("button", name="Mahsulotni saqlash").click()
        self.page.get_by_text("K-001-QORA-44").wait_for(state="visible")

        self.page.get_by_role("button", name="Inventar").click()
        self.page.locator('[data-opening-sku="K-001-QORA-44"]').fill("5")
        self.page.get_by_role("button", name="Inventarizatsiyani tasdiqlash").click()
        self.page.get_by_text("Boshlang‘ich inventarizatsiya saqlandi.").wait_for(state="visible")

        self.page.get_by_role("button", name="Sotuv").click()
        self.page.locator("#sale-qty").fill("2")
        self.page.get_by_role("button", name="Sotuvni tasdiqlash").click()
        self.page.get_by_text("Sotuv qayd qilindi.").wait_for(state="visible")

        self.page.get_by_role("button", name="Kirim").click()
        self.page.locator("#receipt-qty").fill("3")
        self.page.get_by_role("button", name="Kirimni saqlash").click()
        self.page.get_by_text("Tovar kirimi saqlandi.").wait_for(state="visible")

        self.page.get_by_role("button", name="Qoldiq").click()
        self.page.get_by_text("6 dona").wait_for(state="visible")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),
                             self.page.evaluate("window.innerWidth"))
        self.assertEqual(self.products[0]["quantity"], 6)

    def test_profile_setup_hides_sales_until_enabled(self):
        self.page.goto(self.base_url + "/retail_clothing_mini_app.html")
        self.page.get_by_role("button", name="Profilni yoqish").wait_for(state="visible")
        self.assertTrue(self.page.locator("#app").is_hidden())
        self.assertTrue(self.page.locator("#nav").is_hidden())


if __name__ == "__main__":
    unittest.main()
