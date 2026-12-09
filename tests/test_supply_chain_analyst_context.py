"""Regression tests for question-scoped AI analyst evidence packets."""
import unittest

import supply_chain_analyst as analyst


class AnalystContextTests(unittest.TestCase):
    def test_model_fallback_attempts_are_unique_and_bounded(self):
        self.assertEqual(
            analyst.bounded_model_attempts(
                ["gemini-primary", "gemini-primary", "gemini-fast", "gemini-slow"],
                max_attempts=3,
            ),
            ["gemini-primary", "gemini-fast", "gemini-slow"],
        )

    def test_model_fallback_attempts_keep_primary_first(self):
        self.assertEqual(
            analyst.bounded_model_attempts(["primary", "fast", "slow"], max_attempts=2),
            ["primary", "fast"],
        )

    def setUp(self):
        self.snapshot = {
            "data_counts": {"products": 2, "suppliers": 1},
            "products": [{"sku": "P1", "name": "Paxta", "quantity": 5}],
            "suppliers": [{"id": "S1", "name": "Atlas"}],
            "orders": [{"sku": "P1", "status": "ordered"}],
            "shipments": [{"id": "SH1", "status": "dispatched"}],
            "vehicles": [{"id": "V1"}],
            "demand_history": [{"sku": "P1", "month": "2026-01", "quantity": 10}],
            "inventory_summary": {"total_inventory_value": 500},
            "computed_metrics": [{"sku": "P1", "days_of_stock_cover": 2}],
            "smart_procurement_plan": {"ready_count": 1},
            "computed_reports": {"forecast": "forecast evidence", "abc": "ABC evidence"},
            "overstock_estimate": {"value": 100},
            "kpi_availability": {"inventory_turnover": {"status": "not_calculable"}},
            "risk_assessment": [{"title": "Low stock"}],
            "analyst_brief": {
                "inventory": {"low_stock_count": 1},
                "procurement": {"open_order_count": 1},
                "supplier_evidence": [{"supplier": "Atlas", "rating": 4.5}],
                "supplier_delivery_reliability": {"status": "not_measurable"},
                "logistics": {"shipment_count": 1},
                "risks": [{"type": "low_stock"}],
                "data_gaps": ["haqiqiy yetkazib berish sanalari"],
            },
            "rules": ["No invented values"],
        }

    def test_procurement_question_gets_purchase_evidence_not_logistics(self):
        packet = analyst.select_question_context(self.snapshot, "Nimani buyurtma qilishim kerak?")
        self.assertEqual(packet["analysis_scope"]["domain"], "procurement")
        self.assertIn("smart_procurement_plan", packet)
        self.assertIn("demand_history", packet)
        self.assertNotIn("vehicles", packet)
        self.assertNotIn("shipments", packet)

    def test_supplier_question_does_not_claim_unmeasured_reliability(self):
        packet = analyst.select_question_context(self.snapshot, "Qaysi yetkazib beruvchi xavfli?")
        self.assertEqual(packet["analysis_scope"]["domain"], "supplier")
        brief = packet["analyst_brief"]
        self.assertEqual(brief["supplier_delivery_reliability"]["status"], "not_measurable")
        self.assertIn("supplier_evidence", brief)
        self.assertNotIn("inventory", brief)
        self.assertNotIn("smart_procurement_plan", packet)

    def test_finance_question_gets_finance_kpis(self):
        packet = analyst.select_question_context(self.snapshot, "Omborda qancha pulim band?")
        self.assertEqual(packet["analysis_scope"]["domain"], "finance")
        self.assertIn("inventory_summary", packet)
        self.assertIn("kpi_availability", packet)
        self.assertNotIn("shipments", packet)

    def test_forecast_question_gets_history_and_forecast_report_only(self):
        packet = analyst.select_question_context(self.snapshot, "Talab prognozi va mavsumiylikni ko‘rsat")
        self.assertEqual(packet["analysis_scope"]["domain"], "forecast")
        self.assertIn("demand_history", packet)
        self.assertEqual(packet["computed_reports"], {"forecast": "forecast evidence"})
        self.assertNotIn("abc", packet["computed_reports"])

    def test_inventory_question_gets_stock_evidence(self):
        packet = analyst.select_question_context(self.snapshot, "Qaysi mahsulot tugayapti?")
        self.assertEqual(packet["analysis_scope"]["domain"], "inventory")
        self.assertIn("computed_metrics", packet)
        self.assertIn("risk_assessment", packet)
        self.assertNotIn("vehicles", packet)

    def test_cross_functional_advice_uses_compact_overview(self):
        packet = analyst.select_question_context(
            self.snapshot,
            "Bugungi korxona ma’lumotlariga qarab eng muhim 3 ta amaliy Supply Chain tavsiyasini ber."
        )
        self.assertEqual(packet["analysis_scope"]["domain"], "overview")
        self.assertIn("inventory_summary", packet)
        self.assertIn("analyst_brief", packet)
        self.assertIn("supplier_evidence", packet["analyst_brief"])
        self.assertNotIn("products", packet)
        self.assertNotIn("vehicles", packet)

    def test_cross_functional_analysis_uses_overview_not_single_domain(self):
        packet = analyst.select_question_context(
            self.snapshot,
            "Korxonaning ombor, xarid, yetkazib beruvchilar va logistika holatini tahlil qil."
        )
        self.assertEqual(packet["analysis_scope"]["domain"], "overview")
        brief = packet["analyst_brief"]
        self.assertIn("inventory", brief)
        self.assertIn("procurement", brief)
        self.assertIn("logistics", brief)
        self.assertEqual(brief["supplier_delivery_reliability"]["status"], "not_measurable")

    def test_general_question_keeps_full_context_without_mutating_source(self):
        before = dict(self.snapshot)
        packet = analyst.select_question_context(self.snapshot, "Korxonam haqida qanday fikrdasan?")
        self.assertEqual(packet["analysis_scope"]["domain"], "general")
        self.assertIn("vehicles", packet)
        self.assertIn("smart_procurement_plan", packet)
        self.assertEqual(self.snapshot, before)


if __name__ == "__main__":
    unittest.main()
