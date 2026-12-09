"""Regression tests for evidence-based Smart Procurement calculations."""
import unittest

import smart_procurement as procurement


class SmartProcurementTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "products": {"P1": {"sku": "P1", "name": "Paxta ipi", "quantity": 2,
                "unit": "kg", "unit_cost": 100, "safety_stock": 5, "supplier_id": "S1"}},
            "suppliers": {"S1": {"id": "S1", "name": "Atlas", "lead_time_days": 10, "rating": 4.5}},
            "demand_history": [
                {"sku": "P1", "month": "2026-01", "quantity": 10},
                {"sku": "P1", "month": "2026-02", "quantity": 20},
                {"sku": "P1", "month": "2026-03", "quantity": 30},
            ],
            "orders": [
                {"sku": "P1", "quantity": 3, "status": "ordered"},
                {"sku": "P1", "quantity": 100, "status": "draft"},
                {"sku": "P1", "quantity": 50, "status": "received"},
                {"sku": "P1", "quantity": 70, "status": "cancelled"},
            ],
        }

    def test_weighted_demand_and_confirmed_inbound_only(self):
        plan = procurement.build_purchase_plan(self.snapshot)
        item = plan["items"][0]
        self.assertEqual(item["status"], "ready")
        self.assertEqual(item["monthly_demand"], 23.3333)
        self.assertEqual(item["confirmed_inbound"], 3)
        self.assertEqual(item["draft_inbound_excluded"], 100)
        self.assertAlmostEqual(item["purchase_quantity"], (23.3333333333 / 30 * 10) + 5 - 2 - 3, places=3)

    def test_requires_three_months_and_explicit_safety_stock(self):
        self.snapshot["demand_history"] = self.snapshot["demand_history"][:2]
        del self.snapshot["products"]["P1"]["safety_stock"]
        item = procurement.build_purchase_plan(self.snapshot)["items"][0]
        self.assertEqual(item["status"], "blocked")
        self.assertTrue(any("3 oylik" in reason for reason in item["reasons"]))
        self.assertTrue(any("xavfsizlik zaxirasi" in reason for reason in item["reasons"]))

    def test_missing_supplier_or_price_keeps_quantity_but_blocks_draft(self):
        self.snapshot["products"]["P1"].pop("supplier_id")
        self.snapshot["products"]["P1"]["unit_cost"] = 0
        self.snapshot["suppliers"]["S2"] = {"id": "S2", "name": "Bunyod", "lead_time_days": 6}
        self.snapshot["orders"] = []
        item = procurement.build_purchase_plan(self.snapshot)["items"][0]
        self.assertEqual(item["status"], "needs_setup")
        self.assertGreater(item["purchase_quantity"], 0)
        self.assertTrue(any("yetkazib beruvchi" in reason for reason in item["setup_gaps"]))
        self.assertTrue(any("tannarxi" in reason for reason in item["setup_gaps"]))

    def test_covered_stock_does_not_create_purchase(self):
        self.snapshot["products"]["P1"]["quantity"] = 100
        item = procurement.build_purchase_plan(self.snapshot)["items"][0]
        self.assertEqual(item["status"], "covered")
        self.assertEqual(item["purchase_quantity"], 0)

    def test_ambiguous_supplier_is_not_guessed(self):
        self.snapshot["suppliers"]["S2"] = {"id": "S2", "name": "Bunyod", "lead_time_days": 5}
        self.snapshot["products"]["P1"].pop("supplier_id")
        self.snapshot["orders"] = []
        item = procurement.build_purchase_plan(self.snapshot)["items"][0]
        self.assertEqual(item["status"], "blocked")
        self.assertTrue(any("yetkazish muddati" in reason for reason in item["reasons"]))

    def test_duplicate_month_uses_latest_record_value(self):
        self.snapshot["demand_history"].append({"sku": "P1", "month": "2026-03", "quantity": 40})
        item = procurement.build_purchase_plan(self.snapshot)["items"][0]
        self.assertEqual(item["monthly_demand"], 26.6667)


if __name__ == "__main__":
    unittest.main()
