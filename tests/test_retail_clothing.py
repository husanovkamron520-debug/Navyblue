import copy
import unittest

import retail_clothing


def sample_snapshot():
    return {
        "business_profile": "retail_clothing",
        "opening_inventory": {"status": "applied", "currency": "UZS"},
        "products": {
            "DR-BLK-44": {
                "sku": "DR-BLK-44", "name": "Ko'ylak", "parent_sku": "DR-01",
                "variant_color": "Qora", "variant_size": "44",
                "quantity": 3, "unit": "dona", "unit_cost": 80000, "retail_item": True,
            },
            "DR-WHT-46": {
                "sku": "DR-WHT-46", "name": "Ko'ylak", "parent_sku": "DR-01",
                "variant_color": "Oq", "variant_size": "46",
                "quantity": 2, "unit": "dona", "unit_cost": 85000, "retail_item": True,
            },
            "LEGACY-KG": {"sku": "LEGACY-KG", "name": "Legacy stock", "quantity": 1.5, "unit": "kg"},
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
        snapshot.pop("opening_inventory")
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
        snapshot.pop("opening_inventory")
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


    def test_retail_profile_must_be_enabled_before_product_creation(self):
        snapshot = {"products": {}, "movements": []}
        with self.assertRaisesRegex(ValueError, "profilini yoqing"):
            retail_clothing.apply_product_create(snapshot, {
                "sku": "TS-BLK-L", "name": "Futbolka", "color": "Qora", "size": "L",
            })
        profile = retail_clothing.set_retail_profile(snapshot, True, actor_id="owner")
        self.assertEqual(profile["business_profile"], "retail_clothing")
        self.assertEqual(snapshot["business_profile_updated_by"], "owner")

    def test_create_product_preserves_alpha_and_numeric_sizes_as_text(self):
        snapshot = sample_snapshot()
        retail_clothing.set_retail_profile(snapshot, True)
        first = retail_clothing.apply_product_create(snapshot, {
            "sku": "TS-BLK-L", "name": "Futbolka", "parent_sku": "TS-01",
            "color": "Qora", "size": "L", "unit": "pcs",
            "unit_cost": 45000, "selling_price": 75000,
        })
        second = retail_clothing.apply_product_create(snapshot, {
            "sku": "SH-BLK-40", "name": "Krossovka", "parent_sku": "SH-01",
            "color": "Qora", "size": 40, "unit": "juft",
        })
        self.assertEqual(first["variant_size"], "L")
        self.assertEqual(first["unit"], "dona")
        self.assertEqual(second["variant_size"], "40")
        self.assertEqual(second["unit"], "juft")
        self.assertEqual(snapshot["products"]["TS-BLK-L"]["quantity"], 0)

    def test_duplicate_sku_and_duplicate_variant_combination_are_rejected(self):
        snapshot = {"products": {}, "movements": []}
        retail_clothing.set_retail_profile(snapshot, True)
        retail_clothing.apply_product_create(snapshot, {
            "sku": "TS-BLK-M", "name": "Futbolka", "parent_sku": "TS-01",
            "color": "Qora", "size": "M",
        })
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "kombinatsiyasi"):
            retail_clothing.apply_product_create(snapshot, {
                "sku": "TS-BLK-M-2", "name": "Futbolka", "parent_sku": "TS-01",
                "color": "Qora", "size": "M",
            })
        self.assertEqual(snapshot, before)
        with self.assertRaisesRegex(ValueError, "SKU avval mavjud"):
            retail_clothing.apply_product_create(snapshot, {
                "sku": "ts-blk-m", "name": "Boshqa",
            })
        self.assertEqual(snapshot, before)

    def test_catalog_is_allow_listed_and_profile_cannot_be_disabled_after_activity(self):
        snapshot = {"products": {}, "movements": []}
        retail_clothing.set_retail_profile(snapshot, True)
        retail_clothing.apply_product_create(snapshot, {
            "sku": "DR-WHT-44", "name": "Ko'ylak", "color": "Oq", "size": 44,
        })
        catalog = retail_clothing.list_catalog(snapshot)
        self.assertTrue(catalog["profile_enabled"])
        self.assertEqual(catalog["currency"], "UZS")
        self.assertEqual(catalog["items"][0]["variant_size"], "44")
        self.assertNotIn("created_by", catalog["items"][0])
        snapshot["opening_inventory"] = {"status": "applied"}
        with self.assertRaisesRegex(ValueError, "o'chirib bo'lmaydi"):
            retail_clothing.set_retail_profile(snapshot, False)


    def test_opening_inventory_requires_count_for_every_variant(self):
        snapshot = sample_snapshot()
        snapshot.pop("opening_inventory")
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "barcha SKU variantlari"):
            retail_clothing.apply_opening_inventory(snapshot, {
                "lines": [{"sku": "DR-BLK-44", "counted_quantity": 6}],
            })
        self.assertEqual(snapshot, before)


    def test_retail_catalog_and_sales_do_not_touch_legacy_supply_chain_products(self):
        snapshot = sample_snapshot()
        catalog = retail_clothing.list_catalog(snapshot)
        self.assertEqual(catalog["count"], 2)
        before = snapshot["products"]["LEGACY-KG"]["quantity"]
        with self.assertRaisesRegex(ValueError, "Mahsulot topilmadi"):
            retail_clothing.apply_sale(snapshot, {"lines": [
                {"sku": "LEGACY-KG", "quantity": 1, "unit_price": 1000},
            ]})
        self.assertEqual(snapshot["products"]["LEGACY-KG"]["quantity"], before)


    def test_stock_in_updates_only_selected_variant_and_weighted_average_cost(self):
        snapshot = sample_snapshot()
        result = retail_clothing.apply_stock_in(snapshot, {
            "lines": [{"sku": "DR-BLK-44", "quantity": 2, "unit_cost": 100000}],
            "note": "Yangi partiya",
        }, actor_id="warehouse")
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["quantity"], 5)
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["unit_cost"], 88000)
        self.assertEqual(snapshot["products"]["DR-WHT-46"]["quantity"], 2)
        self.assertEqual(snapshot["products"]["LEGACY-KG"]["quantity"], 1.5)
        self.assertEqual(result["received"][0]["new_quantity"], 5)
        self.assertEqual(snapshot["movements"][-1]["source"], "retail_stock_in")

    def test_stock_in_rejects_unknown_or_duplicate_skus_atomically(self):
        snapshot = sample_snapshot()
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "topilmadi"):
            retail_clothing.apply_stock_in(snapshot, {"lines": [
                {"sku": "LEGACY-KG", "quantity": 1},
            ]})
        with self.assertRaisesRegex(ValueError, "takrorlangan"):
            retail_clothing.apply_stock_in(snapshot, {"lines": [
                {"sku": "DR-BLK-44", "quantity": 1},
                {"sku": "dr-blk-44", "quantity": 2},
            ]})
        self.assertEqual(snapshot, before)


    def test_catalog_exposes_recent_sales_and_remaining_returnable_quantity(self):
        snapshot = sample_snapshot()
        sale = retail_clothing.apply_sale(snapshot, {"sale_id": "SALE-HISTORY", "lines": [
            {"sku": "DR-BLK-44", "quantity": 2, "unit_price": 120000},
        ]})
        line_id = sale["lines"][0]["id"]
        before = retail_clothing.list_catalog(snapshot)
        self.assertEqual(before["recent_sales"][0]["id"], "SALE-HISTORY")
        self.assertEqual(before["recent_sales"][0]["lines"][0]["returnable_quantity"], 2)
        retail_clothing.apply_return(snapshot, {
            "sale_id": "SALE-HISTORY", "condition": "resalable",
            "lines": [{"sale_line_id": line_id, "quantity": 1}],
        })
        after = retail_clothing.list_catalog(snapshot)
        self.assertEqual(after["recent_sales"][0]["lines"][0]["returnable_quantity"], 1)



    def test_cycle_stocktake_updates_only_counted_retail_variants_and_records_difference(self):
        snapshot = sample_snapshot()
        result = retail_clothing.apply_stocktake(snapshot, {
            "lines": [{"sku": "DR-BLK-44", "counted_quantity": 1}],
        }, actor_id="counter")
        self.assertEqual(result["counted_variants"], 1)
        self.assertEqual(snapshot["products"]["DR-BLK-44"]["quantity"], 1)
        self.assertEqual(snapshot["products"]["DR-WHT-46"]["quantity"], 2)
        self.assertEqual(snapshot["movements"][-1]["source"], "retail_stocktake")
        self.assertEqual(snapshot["movements"][-1]["quantity"], 2)
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "topilmadi"):
            retail_clothing.apply_stocktake(snapshot, {
                "lines": [{"sku": "UNKNOWN", "counted_quantity": 4}],
            })
        self.assertEqual(snapshot, before)


    def test_create_multiple_variants_under_one_parent_is_atomic(self):
        snapshot = {"products": {}, "movements": []}
        retail_clothing.set_retail_profile(snapshot, True)
        result = retail_clothing.apply_product_create(snapshot, {
            "name": "Futbolka", "parent_sku": "TS-01", "unit": "dona",
            "variants": [
                {"sku": "TS-01-BLK-S", "color": "Qora", "size": "S", "quantity": 2},
                {"sku": "TS-01-BLK-M", "color": "Qora", "size": "M", "quantity": 1},
                {"sku": "TS-01-WHT-S", "color": "Oq", "size": "S", "quantity": 3},
            ],
        })
        self.assertEqual(result["variant_count"], 3)
        self.assertEqual(snapshot["products"]["TS-01-BLK-S"]["quantity"], 2)
        self.assertEqual(snapshot["products"]["TS-01-BLK-M"]["quantity"], 1)
        self.assertEqual(snapshot["products"]["TS-01-WHT-S"]["quantity"], 3)
        self.assertEqual(snapshot["opening_inventory"]["status"], "applied")
        self.assertEqual(len(retail_clothing.list_catalog(snapshot)["groups"]), 1)
        self.assertEqual(retail_clothing.list_catalog(snapshot)["groups"][0]["variant_count"], 3)
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, "kombinatsiyasi"):
            retail_clothing.apply_product_create(snapshot, {
                "name": "Futbolka", "parent_sku": "TS-01",
                "variants": [
                    {"sku": "TS-01-GRN-S", "color": "Yashil", "size": "S"},
                    {"sku": "TS-01-BLK-S-2", "color": "Qora", "size": "S"},
                ],
            })
        self.assertEqual(snapshot, before)

    def test_catalog_exposes_variant_groups_stock_valuation_alerts_and_movements(self):
        snapshot = sample_snapshot()
        retail_clothing.apply_sale(snapshot, {"sale_id": "SALE-AUDIT", "lines": [
            {"sku": "DR-BLK-44", "quantity": 1, "unit_price": 120000},
        ]})
        catalog = retail_clothing.list_catalog(snapshot)
        self.assertEqual(catalog["count"], 2)
        self.assertEqual(len(catalog["groups"]), 1)
        self.assertEqual(catalog["groups"][0]["variant_count"], 2)
        self.assertEqual(catalog["groups"][0]["total_quantity"], 4)
        self.assertEqual(catalog["analytics"]["stock_cost_value"], 330000)
        self.assertEqual(catalog["analytics"]["stock_retail_value"], 0)
        self.assertEqual(catalog["analytics"]["total_units"], 4)
        self.assertEqual(catalog["analytics"]["low_count"], 2)
        self.assertEqual(catalog["recent_movements"][0]["source"], "retail_sale")
        self.assertEqual(catalog["recent_movements"][0]["sku"], "DR-BLK-44")

    def test_catalog_alerts_use_reorder_point_and_keep_zero_stock_separate(self):
        snapshot = sample_snapshot()
        snapshot["products"]["DR-BLK-44"]["reorder_point"] = 3
        snapshot["products"]["DR-WHT-46"]["quantity"] = 0
        catalog = retail_clothing.list_catalog(snapshot)
        self.assertEqual({row["stock_status"] for row in catalog["alerts"]}, {"low", "empty"})
        self.assertEqual(catalog["analytics"]["low_count"], 1)
        self.assertEqual(catalog["analytics"]["empty_count"], 1)

    def test_stock_in_does_not_guess_average_when_existing_stock_cost_is_unknown(self):
        snapshot = sample_snapshot()
        snapshot["products"]["DR-BLK-44"]["unit_cost"] = None
        result = retail_clothing.apply_stock_in(snapshot, {
            "lines": [{"sku": "DR-BLK-44", "quantity": 2, "unit_cost": 100000}],
        })
        self.assertIsNone(snapshot["products"]["DR-BLK-44"]["unit_cost"])
        self.assertEqual(snapshot["movements"][-1]["unit_cost"], 100000)
        self.assertEqual(result["received"][0]["purchase_unit_cost"], 100000)


if __name__ == "__main__":
    unittest.main()
