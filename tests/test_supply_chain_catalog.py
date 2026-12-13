import unittest

import supply_chain_catalog as catalog


class FlexibleCatalogTests(unittest.TestCase):
    def test_normalize_unit_aliases(self):
        cases = [
            ("l", "L"), ("litr", "L"), ("liter", "L"),
            ("kg", "kg"), ("gramm", "g"), ("tonna", "t"),
            ("metr", "m"), ("juft", "juft"), ("pcs", "dona"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(catalog.normalize_unit(raw), expected)

    def test_unit_is_not_inferred_from_product_name(self):
        self.assertEqual(catalog.normalize_unit(None, "dona"), "dona")
        self.assertEqual(catalog.normalize_unit("L"), "L")

    def test_converts_only_compatible_dimensions(self):
        self.assertAlmostEqual(catalog.convert_quantity(1500, "g", "kg"), 1.5)
        self.assertAlmostEqual(catalog.convert_quantity(2, "L", "ml"), 2000)
        self.assertAlmostEqual(catalog.convert_quantity(250, "cm", "m"), 2.5)
        with self.assertRaisesRegex(ValueError, "birlik"):
            catalog.convert_quantity(1, "L", "kg")
        with self.assertRaisesRegex(ValueError, "birlik"):
            catalog.convert_quantity(1, "dona", "juft")

    def test_numeric_and_alpha_sizes_are_preserved_as_text(self):
        self.assertEqual(catalog.normalize_variant_value(40), "40")
        self.assertEqual(catalog.normalize_variant_value("L"), "L")
        self.assertEqual(catalog.variant_label("Qora", 40), "Qora / 40")

    def test_variant_row_keeps_legacy_sku_level_fields(self):
        product = {"sku": "SH-01-BLK-40", "name": "Krossovka", "quantity": 3, "unit": "juft"}
        row = catalog.attach_variant(product, parent_sku="SH-01", color="Qora", size=40)
        self.assertEqual(row["sku"], "SH-01-BLK-40")
        self.assertEqual(row["quantity"], 3)
        self.assertEqual(row["parent_sku"], "SH-01")
        self.assertEqual(row["variant_color"], "Qora")
        self.assertEqual(row["variant_size"], "40")
        self.assertEqual(row["variant_label"], "Qora / 40")


if __name__ == "__main__":
    unittest.main()
