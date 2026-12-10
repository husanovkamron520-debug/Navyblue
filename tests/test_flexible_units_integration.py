import unittest

import supply_chain as sc
import supply_chain_catalog as catalog
import supply_chain_mini_app_import as inventory_import


def empty_data():
    return {"version": 1, "products": {}, "movements": [], "suppliers": {}, "orders": [],
            "vehicles": [], "shipments": [], "demand_history": [], "scenarios": [], "alert_state": {}}


class FlexibleUnitParserTests(unittest.TestCase):
    def test_add_product_uses_explicit_litre_unit_not_product_name(self):
        data = empty_data()
        sc._parse_add_product(data, "Yog' 20 L")
        product = next(iter(data["products"].values()))
        self.assertEqual(product["unit"], "L")
        self.assertEqual(product["quantity"], 20)

    def test_add_clothing_product_does_not_treat_size_l_as_litre(self):
        data = empty_data()
        sc._parse_add_product(data, "Futbolka L 5 dona")
        product = next(iter(data["products"].values()))
        self.assertEqual(product["unit"], "dona")
        self.assertIn("L", product["name"])

    def test_add_product_uses_metre_unit_only_after_quantity(self):
        data = empty_data()
        sc._parse_add_product(data, "Mato 25 m")
        product = next(iter(data["products"].values()))
        self.assertEqual(product["unit"], "m")
        self.assertEqual(product["quantity"], 25)

    def test_movement_converts_millilitres_to_litres(self):
        data = empty_data()
        data["products"]["OIL-1"] = {
            "sku": "OIL-1", "name": "Yog'", "quantity": 1, "unit": "L",
            "reorder_point": 0,
        }
        sc._parse_move(data, "Yog' 500 ml keldi", "in")
        self.assertAlmostEqual(data["products"]["OIL-1"]["quantity"], 1.5)

    def test_alpha_size_l_is_not_a_unit_in_clothing_movement(self):
        data = empty_data()
        data["products"]["TS-BLK-L"] = {
            "sku": "TS-BLK-L", "name": "Futbolka", "quantity": 5, "unit": "dona",
            "variant_color": "Qora", "variant_size": "L", "variant_label": "Qora / L",
        }
        sc._parse_move(data, "Futbolka qora L 2 dona chiqim", "out")
        self.assertEqual(data["products"]["TS-BLK-L"]["quantity"], 3)

    def test_numeric_shoe_size_40_is_not_taken_as_movement_quantity(self):
        data = empty_data()
        data["products"]["SH-BLK-40"] = {
            "sku": "SH-BLK-40", "name": "Krossovka", "quantity": 7, "unit": "juft",
            "variant_color": "Qora", "variant_size": "40", "variant_label": "Qora / 40",
        }
        sc._parse_move(data, "Krossovka qora 40 2 juft chiqim", "out")
        self.assertEqual(data["products"]["SH-BLK-40"]["quantity"], 5)

    def test_incompatible_movement_units_are_rejected_without_stock_change(self):
        data = empty_data()
        data["products"]["OIL-1"] = {
            "sku": "OIL-1", "name": "Yog'", "quantity": 1, "unit": "L",
        }
        with self.assertRaisesRegex(ValueError, "birlik mos emas"):
            sc._parse_move(data, "Yog' 500 kg keldi", "in")
        self.assertEqual(data["products"]["OIL-1"]["quantity"], 1)
        self.assertEqual(data["movements"], [])


class FlexibleVariantImportTests(unittest.TestCase):
    def test_import_preserves_color_alpha_size_and_numeric_size(self):
        payload = {
            "operation_id": "variant-test-001",
            "expected_version": 1,
            "rows": [
                {"sku": "TS-BLK-L", "name": "Futbolka", "quantity": 4,
                 "unit": "pcs", "color": "Qora", "size": "L", "parent_sku": "TS-01"},
                {"sku": "SH-BLK-40", "name": "Krossovka", "quantity": 2,
                 "unit": "juft", "color": "Qora", "size": 40, "parent_sku": "SH-01"},
            ],
        }
        _, _, rows, _, _, _ = inventory_import.normalize_payload(payload)
        snapshot = empty_data()
        result = inventory_import.mutate_inventory(snapshot, rows)
        self.assertEqual(result["created"], 2)
        self.assertEqual(snapshot["products"]["TS-BLK-L"]["unit"], "dona")
        self.assertEqual(snapshot["products"]["TS-BLK-L"]["variant_size"], "L")
        self.assertEqual(snapshot["products"]["TS-BLK-L"]["variant_label"], "Qora / L")
        self.assertEqual(snapshot["products"]["SH-BLK-40"]["variant_size"], "40")
        self.assertEqual(snapshot["products"]["SH-BLK-40"]["variant_label"], "Qora / 40")
        self.assertEqual(snapshot["products"]["SH-BLK-40"]["parent_sku"], "SH-01")

    def test_import_rejects_duplicate_variant_sku_case_insensitively(self):
        payload = {
            "operation_id": "variant-test-002",
            "expected_version": 1,
            "rows": [
                {"sku": "TS-BLK-L", "name": "Futbolka", "quantity": 1},
                {"sku": "ts-blk-l", "name": "Futbolka", "quantity": 2},
            ],
        }
        with self.assertRaisesRegex(inventory_import.ImportValidationError, "takroriy SKU"):
            inventory_import.normalize_payload(payload)


if __name__ == "__main__":
    unittest.main()
