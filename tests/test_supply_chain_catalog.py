import unittest

import supply_chain_catalog as catalog


class InventoryCatalogTests(unittest.TestCase):
    def test_variant_sizes_remain_text(self):
        self.assertEqual(catalog.normalize_variant_value("  40  "), "40")
        self.assertEqual(catalog.normalize_variant_value(40), "40")
        self.assertEqual(catalog.normalize_variant_value("XL"), "XL")
        self.assertEqual(catalog.variant_label("Qora", 40), "Qora / 40")

    def test_explicit_units_are_normalized_without_inference(self):
        self.assertEqual(catalog.normalize_unit("pcs"), "dona")
        self.assertEqual(catalog.normalize_unit("pair"), "juft")
        self.assertIsNone(catalog.normalize_unit(None))
        self.assertEqual(catalog.normalize_unit("L"), "L")

    def test_unit_conversion_rejects_incompatible_dimensions(self):
        self.assertAlmostEqual(catalog.convert_quantity(1000, "ml", "L"), 1.0)
        with self.assertRaisesRegex(ValueError, "birlik mos emas"):
            catalog.convert_quantity(1, "kg", "L")

    def test_attach_variant_keeps_size_separate_from_physical_unit(self):
        product = catalog.attach_variant(
            {"sku": "SH-BLK-40", "unit": "juft", "quantity": 2},
            parent_sku="SH-01", color="Qora", size=40,
        )
        self.assertEqual(product["variant_size"], "40")
        self.assertEqual(product["variant_label"], "Qora / 40")
        self.assertEqual(product["unit"], "juft")


if __name__ == "__main__":
    unittest.main()
