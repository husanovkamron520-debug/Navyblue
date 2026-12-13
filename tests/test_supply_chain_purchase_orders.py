"""Tests for Mini App purchase order lifecycle and inventory receiving."""
import copy
import unittest
from datetime import date, timedelta

import supply_chain


class PurchaseOrderLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "products": {
                "SKU-1": {"sku": "SKU-1", "name": "Yog‘", "quantity": 10,
                          "unit": "L", "unit_cost": 100, "reorder_point": 2}
            },
            "suppliers": {
                "SUP-1": {"id": "SUP-1", "name": "Atlas", "lead_time_days": 3}
            },
            "orders": [],
            "movements": [],
        }

    def create_payload(self):
        return {
            "action": "create", "sku": "SKU-1", "supplier_id": "SUP-1",
            "quantity": 5, "unit_price": 200,
            "expected_date": (date.today() + timedelta(days=5)).isoformat(),
        }

    def test_create_creates_draft_without_changing_stock(self):
        before = copy.deepcopy(self.snapshot["products"])
        result = supply_chain.apply_purchase_order_mutation(
            self.snapshot, self.create_payload(), actor_id="tester")
        self.assertEqual(result["action"], "created")
        self.assertEqual(result["order"]["status"], "draft")
        self.assertEqual(result["order"]["source"], "mini_app")
        self.assertEqual(self.snapshot["products"], before)
        self.assertEqual(self.snapshot["movements"], [])

    def test_duplicate_active_draft_for_same_sku_is_blocked(self):
        supply_chain.apply_purchase_order_mutation(self.snapshot, self.create_payload())
        with self.assertRaisesRegex(ValueError, "faol draft"):
            supply_chain.apply_purchase_order_mutation(self.snapshot, self.create_payload())

    def test_ordered_then_receive_updates_stock_avco_and_movement_once(self):
        created = supply_chain.apply_purchase_order_mutation(
            self.snapshot, self.create_payload())
        order_id = created["order"]["id"]
        supply_chain.apply_purchase_order_mutation(
            self.snapshot, {"action": "mark_ordered", "order_id": order_id})
        self.assertEqual(self.snapshot["orders"][0]["status"], "ordered")
        received = supply_chain.apply_purchase_order_mutation(
            self.snapshot, {"action": "receive", "order_id": order_id})
        self.assertEqual(received["status"], "received")
        self.assertEqual(self.snapshot["products"]["SKU-1"]["quantity"], 15)
        self.assertAlmostEqual(self.snapshot["products"]["SKU-1"]["unit_cost"], 400 / 3)
        self.assertEqual(len(self.snapshot["movements"]), 1)
        self.assertEqual(self.snapshot["movements"][0]["order_id"], order_id)
        before = copy.deepcopy(self.snapshot)
        with self.assertRaisesRegex(ValueError, "Takroriy qabul"):
            supply_chain.apply_purchase_order_mutation(
                self.snapshot, {"action": "receive", "order_id": order_id})
        self.assertEqual(self.snapshot, before)

    def test_receive_failure_does_not_partially_change_snapshot(self):
        created = supply_chain.apply_purchase_order_mutation(
            self.snapshot, self.create_payload())
        order_id = created["order"]["id"]
        supply_chain.apply_purchase_order_mutation(
            self.snapshot, {"action": "mark_ordered", "order_id": order_id})
        self.snapshot["products"]["SKU-1"]["unit_cost"] = 0
        before = copy.deepcopy(self.snapshot)
        with self.assertRaisesRegex(ValueError, "tannarxi kiritilmagan"):
            supply_chain.apply_purchase_order_mutation(
                self.snapshot, {"action": "receive", "order_id": order_id})
        self.assertEqual(self.snapshot, before)

    def test_cancelled_order_never_changes_stock(self):
        created = supply_chain.apply_purchase_order_mutation(
            self.snapshot, self.create_payload())
        order_id = created["order"]["id"]
        result = supply_chain.apply_purchase_order_mutation(
            self.snapshot, {"action": "cancel", "order_id": order_id})
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(self.snapshot["products"]["SKU-1"]["quantity"], 10)
        self.assertEqual(self.snapshot["movements"], [])

    def test_ordered_action_rejects_overdue_draft(self):
        created = supply_chain.apply_purchase_order_mutation(
            self.snapshot, self.create_payload())
        order = self.snapshot["orders"][0]
        order["expected_date"] = (date.today() - timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "Muddati o'tgan"):
            supply_chain.apply_purchase_order_mutation(
                self.snapshot, {"action": "mark_ordered", "order_id": created["order"]["id"]})


if __name__ == "__main__":
    unittest.main()
