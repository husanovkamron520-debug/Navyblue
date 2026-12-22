"""Regression tests for Reporting 2.0 and procurement data quality."""
import unittest
import zipfile
import io

import supply_chain


class ReportingDataQualityTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "products": {
                "P-001": {"sku": "P-001", "name": "Shakar", "quantity": 150, "unit": "qop",
                          "reorder_point": 200, "unit_cost": 12400.0, "annual_demand": 1200},
                "P-036": {"sku": "P-036", "name": "Un Premium", "quantity": 0, "unit": "kg",
                          "reorder_point": 0, "unit_cost": 0, "annual_demand": 0},
            },
            "suppliers": {"SUP-1": {"id": "SUP-1", "name": "Atlas Supplier", "contact": "", "lead_time_days": 5, "rating": 4.5}},
            "orders": [{"id": "PO-1", "sku": "P-001", "supplier_id": "SUP-1", "quantity": 2000,
                        "unit_price": 12400.0, "expected_date": "2026-12-02", "status": "draft"}],
            "shipments": [], "demand_history": [], "scenarios": [],
        }

    def test_countable_purchase_units_round_up(self):
        self.assertEqual(supply_chain._purchase_quantity_for_unit(151.2, "qop"), 152.0)
        self.assertEqual(supply_chain._purchase_quantity_for_unit(151.9048, "kg"), 151.905)

    def test_duplicate_draft_is_found_only_for_exact_business_key(self):
        duplicate = supply_chain._find_matching_draft_order(
            self.data, "P-001", "SUP-1", 2000, 12400.0, "2026-12-02"
        )
        self.assertEqual(duplicate["id"], "PO-1")
        self.assertIsNone(supply_chain._find_matching_draft_order(
            self.data, "P-001", "SUP-1", 1900, 12400.0, "2026-12-02"
        ))

    def test_expired_draft_is_labeled_without_mutating_source(self):
        order = self.data["orders"][0]
        status = supply_chain._effective_order_status(order, today=__import__("datetime").date(2026, 12, 10))
        self.assertEqual(status, "Muddati o‘tgan draft")
        self.assertEqual(order["status"], "draft")

    def test_reports_join_supplier_name_and_flag_data_gaps(self):
        tables = supply_chain._report_tables(self.data)
        order = tables["Buyurtmalar"][1]
        self.assertEqual(order[3], "Atlas Supplier")
        self.assertIn("Ma’lumoti to‘liq bo‘lmagan mahsulotlar", [row[0] for row in tables["Dashboard"]])
        self.assertEqual(tables["Diqqat talab qiladi"][1][0], "P-001")
        self.assertIn("P-036", [row[0] for row in tables["Ma’lumot sifati"][1:]])

    def test_pdf_export_returns_a_real_report_document(self):
        payload = supply_chain._pdf_bytes(self.data)
        self.assertTrue(payload.startswith(b"%PDF-"))
        self.assertGreater(len(payload), 1000)

    def test_xlsx_has_styles_and_filterable_sheets(self):
        payload = supply_chain._xlsx_bytes(self.data)
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            self.assertIn("xl/styles.xml", archive.namelist())
            sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("autoFilter", sheet)
            self.assertIn('s="1"', sheet)


    def test_expired_draft_does_not_block_new_replenishment(self):
        today = __import__("datetime").date(2026, 12, 10)
        self.assertIsNone(supply_chain._active_draft_for_sku(self.data, "P-001", today=today))
        self.assertEqual(supply_chain._open_order_quantity(self.data, "P-001", today=today), 0)

    def test_active_draft_blocks_any_second_draft_for_same_sku(self):
        self.data["orders"][0]["expected_date"] = "2026-12-20"
        active = supply_chain._active_draft_for_sku(
            self.data, "P-001", today=__import__("datetime").date(2026, 12, 10)
        )
        self.assertEqual(active["id"], "PO-1")
        self.assertEqual(supply_chain._open_order_quantity(
            self.data, "P-001", today=__import__("datetime").date(2026, 12, 10)
        ), 2000)

    def test_forecast_ceil_and_overdue_draft_exclusion(self):
        self.data["products"]["P-001"].update({"quantity": 0, "reorder_point": 10, "unit": "qop"})
        self.data["demand_history"] = [
            {"sku": "P-001", "month": "2026-09", "quantity": 100},
            {"sku": "P-001", "month": "2026-10", "quantity": 101},
            {"sku": "P-001", "month": "2026-11", "quantity": 102},
        ]
        metrics = next(x for x in supply_chain._computed_metrics(self.data) if x["sku"] == "P-001")
        # The existing draft is overdue and must not reduce the replenishment recommendation.
        self.assertEqual(metrics["recommended_purchase_quantity"], 112.0)
        self.assertEqual(metrics["weighted_monthly_demand"], 102.0)

    def test_duplicate_draft_audit_is_read_only_and_lists_candidate_ids(self):
        self.data["orders"].append(dict(self.data["orders"][0], id="PO-2", created_at="2026-12-03"))
        before = [dict(x) for x in self.data["orders"]]
        audit = supply_chain._duplicate_draft_audit(self.data)
        self.assertEqual(len(audit), 2)
        self.assertEqual(audit[1][1], "PO-1")
        self.assertEqual(audit[1][2], "PO-2")
        self.assertEqual(self.data["orders"], before)

    def test_forecast_heading_uses_compact_date_label(self):
        tables = supply_chain._report_tables(self.data)
        self.assertIn("Tugash sanasi", tables["Prognoz"][0])
        self.assertNotIn("Taxminiy tugash sanasi", tables["Prognoz"][0])


    def test_pdf_export_splits_long_tables_across_pages(self):
        # A realistic inventory with more than one landscape page of product rows
        # must paginate instead of failing with ReportLab LayoutError.
        for index in range(3, 58):
            sku = f"P-{index:03d}"
            self.data["products"][sku] = {
                "sku": sku, "name": f"Product {index}", "quantity": 100 + index,
                "unit": "kg", "reorder_point": 50, "unit_cost": 12000,
                "annual_demand": 2400,
            }
        payload = supply_chain._pdf_bytes(self.data)
        self.assertTrue(payload.startswith(b"%PDF-"))
        self.assertGreater(len(payload), 5000)


    def test_expired_drafts_are_not_open_or_sendable_in_orders_view(self):
        from datetime import date, timedelta
        today = date.today()
        expired = dict(self.data["orders"][0], id="PO-OLD",
                       expected_date=(today - timedelta(days=1)).isoformat(),
                       quantity=2000, unit_price=12400.0)
        active = dict(self.data["orders"][0], id="PO-ACTIVE",
                      expected_date=(today + timedelta(days=5)).isoformat(),
                      quantity=100, unit_price=100.0)
        self.data["orders"] = [expired, active]

        dashboard = supply_chain._dashboard_text(self.data)
        self.assertIn("Ochiq: **1**", dashboard)
        self.assertIn("Bekor qilinmagan qiymati: **10,000.00**", dashboard)

        order_text = supply_chain._orders_text(self.data)
        self.assertIn("Muddati o‘tgan — yuborilmagan", order_text)
        self.assertIn("Qoralama", order_text)

        keyboard = supply_chain._orders_keyboard(self.data)
        actions = {
            button.callback_data
            for row in keyboard.inline_keyboard
            for button in row
            if button.callback_data
        }
        self.assertIn("sc:ord_cancel:PO-OLD", actions)
        self.assertNotIn("sc:ord_ordered:PO-OLD", actions)
        self.assertIn("sc:ord_ordered:PO-ACTIVE", actions)

if __name__ == "__main__":
    unittest.main()
