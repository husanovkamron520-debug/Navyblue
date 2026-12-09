"""Regression tests for evidence-first AI analyst context."""
import unittest
import supply_chain_analyst as analyst

class AnalystBriefTests(unittest.TestCase):
    def test_flags_zero_and_low_stock_with_evidence(self):
        brief = analyst.build_analyst_brief({"products": {
            "A": {"name": "Alpha", "quantity": 0, "reorder_point": 5, "unit_cost": 10},
            "B": {"name": "Beta", "quantity": 4, "reorder_point": 4, "unit_cost": 3},
            "C": {"name": "Gamma", "quantity": 20, "reorder_point": 5, "unit_cost": 2}}})
        self.assertEqual(brief["inventory"]["zero_stock_count"], 1)
        self.assertEqual(brief["inventory"]["low_stock_count"], 2)
        self.assertEqual(brief["risks"][0]["type"], "stockout")
        self.assertEqual(brief["inventory"]["known_inventory_value"], 52)

    def test_separates_confirmed_inbound_from_draft_orders(self):
        brief = analyst.build_analyst_brief({"products": {"A": {"quantity": 3, "unit_cost": 4, "reorder_point": 2}},
            "orders": [{"sku": "A", "quantity": 5, "status": "ordered"},
                       {"sku": "A", "quantity": 7, "status": "draft"},
                       {"sku": "A", "quantity": 99, "status": "received"},
                       {"sku": "A", "quantity": 99, "status": "cancelled"}]})
        self.assertEqual(brief["procurement"]["confirmed_inbound_quantity_by_sku"], {"A": 5.0})
        self.assertEqual(brief["procurement"]["draft_quantity_by_sku"], {"A": 7.0})

    def test_supplier_reliability_not_claimed_without_actual_delivery_dates(self):
        brief = analyst.build_analyst_brief({"suppliers": {"S1": {"name": "Supplier", "rating": 4.5, "lead_time_days": 8}},
            "orders": [{"supplier_id": "S1", "status": "ordered", "expected_date": "2026-12-20"}]})
        self.assertEqual(brief["supplier_delivery_reliability"]["status"], "not_measurable")
        self.assertIn("haqiqiy yetkazib berish sanalari", brief["data_gaps"])

    def test_missing_cost_is_not_zero_valued(self):
        brief = analyst.build_analyst_brief({"products": {"A": {"quantity": 10, "reorder_point": 2}}})
        self.assertEqual(brief["inventory"]["known_inventory_value"], 0)
        self.assertEqual(brief["inventory"]["unpriced_or_incomplete_count"], 1)
        self.assertIn("mahsulot tannarxi", brief["data_gaps"])

    def test_malformed_records_are_ignored(self):
        brief = analyst.build_analyst_brief({"products": {"bad": None, "ok": {"quantity": "x", "unit_cost": "NaN"}},
            "orders": ["bad"], "suppliers": {"S": []}, "shipments": [None]})
        self.assertEqual(brief["inventory"]["product_count"], 1)
        self.assertEqual(brief["logistics"]["shipment_count"], 0)

if __name__ == "__main__":
    unittest.main()
