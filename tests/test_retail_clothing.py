import copy
import unittest

import retail_clothing


def sample_snapshot():
    return {
        "products": {
            "DR-BLK-44": {
                "sku": "DR-BLK-44", "name": "Ko'ylak", "parent_sku": "DR-01",
                "variant_color": "Qora", "variant_size": "44",
                "quantity": 3, "unit": "dona", "unit_cost": 80000,
            },
            "DR-WHT-46": {
                "sku": "DR-WHT-46", "name": "Ko'ylak", "parent_sku": "DR-01",
                "variant_color": "Oq", "variant_size": "46",
                "quantity": 2, "unit": "dona", "unit_cost": 85000,
            },
        },
        "movements": [],
    }


class RetailClothingDomainTests(unittest.TestCase):
    def test_sale_decrements_only_selected_variant_and_records_uzs(self):
        snapshot = sample_snapshot()
        sale = retail_clothing.apply_sale(snapshot, {
            "sale_id": "SALE-1",
            "lines": [{"sku": "DR-BLK-44", "quantity": 2, "unit_price": 120000}],
            "discount": 10000,
        }, actor_id="tester")

        self.assertEqual(snapshot["products"]["DR-BLK-44"]["quantity"], 1)
        self.assertEqual(snapshot["products"]["DR-WHT-46"]["quantity"], 2)
        self.assertEqual(sale["currency"], "UZS")
        self.assertEqual(sale["subtotal"], 240000)
        self.assertEqual(sale["total"], 230000)
        self.assertEqual(len(snapshot["sales"]), 1)
        self.assertEqual(snapshot["movements"][0]["sale_id"], "SALE-1")
        self.assertEqual(snapshot["movements"][0]["source"], "retail_sale")

    def test_sale_rejects_insufficient_stock_without_partial_mutation(self):
        snapshot = sample_snapshot()
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "Omborda yetarli emas"):
            retail_clothing.apply_sale(snapshot, {
                "lines": [
                    {"sku": "DR-BLK-44", "quantity": 1, "unit_price": 120000},
                    {"sku": "DR-WHT-46", "quantity": 3, "unit_price": 120000},
                ],
            })
        self.assertEqual(snapshot, before)

    def test_sale_rejects_duplicate_sku_lines_and_fractional_quantity(self):
        snapshot = sample_snapshot()
        with self.assertRaisesRegex(ValueError, "takrorlangan"):
            retail_clothing.apply_sale(snapshot, {"lines": [
                {"sku": "DR-BLK-44", "quantity": 1, "unit_price": 100000},
                {"sku": "DR-BLK-44", "quantity": 1, "unit_price": 100000},
            ]})
        with self.assertRaisesRegex(ValueError, "butun son"):
            retail_clothing.apply_sale(snapshot, {"lines": [
                {"sku": "DR-BLK-44", "quantity": 1.5, "unit_price": 100000},
            ]})

    def test_duplicate_sale_id_is_rejected(self):
        snapshot = sample_snapshot()
        payload = {"sale_id": "SALE-2", "lines": [
            {"sku": "DR-BLK-44", "quantity": 1, "unit_price": 100000},
        ]}
        retail_clothing.apply_sale(snapshot, payload)
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "allaqachon"):
            retail_clothing.apply_sale(snapshot, payload)
        self.assertEqual(snapshot, before)

    def test_opening_inventory_applies_once_and_preserves_variant_size_as_text(self):
        snapshot = sample_snapshot()
        result = retail_clothing.apply_opening_inventory(snapshot, {
            "lines": [
                {"sku": "DR-BLK-44", "counted_quantity": 7},
                {"sku": "DR-WHT-46", "counted_quantity": 0},
            ],
        }, actor_id="tester")
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["quantity"], 7)
        self.assertEqual(snapshot["products"]["DR-WHT-46"]["quantity"], 0)
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["variant_size"], "44")
        self.assertEqual(result["currency"], "UZS")
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "avval qo'llangan"):
            retail_clothing.apply_opening_inventory(snapshot, {
                "lines": [{"sku": "DR-BLK-44", "counted_quantity": 8}],
            })
        self.assertEqual(snapshot, before)

    def test_opening_inventory_rejects_duplicates_without_partial_mutation(self):
        snapshot = sample_snapshot()
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "takrorlangan"):
            retail_clothing.apply_opening_inventory(snapshot, {"lines": [
                {"sku": "DR-BLK-44", "counted_quantity": 5},
                {"sku": "dr-blk-44", "counted_quantity": 6},
            ]})
        self.assertEqual(snapshot, before)

    def test_resalable_return_restores_exact_variant_but_damaged_does_not(self):
        snapshot = sample_snapshot()
        sale = retail_clothing.apply_sale(snapshot, {"sale_id": "SALE-3", "lines": [
            {"sku": "DR-BLK-44", "quantity": 2, "unit_price": 120000},
        ]})
        line_id = sale["lines"][0]["id"]
        retail_clothing.apply_return(snapshot, {
            "sale_id": "SALE-3", "condition": "resalable",
            "lines": [{"sale_line_id": line_id, "quantity": 1}],
        })
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["quantity"], 2)
        retail_clothing.apply_return(snapshot, {
            "sale_id": "SALE-3", "condition": "damaged",
            "lines": [{"sale_line_id": line_id, "quantity": 1}],
        })
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["quantity"], 2)
        self.assertEqual(snapshot["movements"][-1]["type"], "return_damaged")

    def test_return_cannot_exceed_sold_quantity(self):
        snapshot = sample_snapshot()
        sale = retail_clothing.apply_sale(snapshot, {"sale_id": "SALE-4", "lines": [
            {"sku": "DR-WHT-46", "quantity": 1, "unit_price": 90000},
        ]})
        line_id = sale["lines"][0]["id"]
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "limit"):
            retail_clothing.apply_return(snapshot, {
                "sale_id": "SALE-4", "condition": "resalable",
                "lines": [{"sale_line_id": line_id, "quantity": 2}],
            })
        self.assertEqual(snapshot, before)


if __name__ == "__main__":
    unittest.main()
