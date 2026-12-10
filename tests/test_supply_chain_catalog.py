import pytest

import supply_chain_catalog as catalog


@pytest.mark.parametrize(("raw", "expected"), [
    ("l", "L"), ("litr", "L"), ("liter", "L"),
    ("kg", "kg"), ("gramm", "g"), ("tonna", "t"),
    ("metr", "m"), ("juft", "juft"), ("pcs", "dona"),
])
def test_normalize_unit_aliases(raw, expected):
    assert catalog.normalize_unit(raw) == expected


def test_unit_is_not_inferred_from_product_name():
    assert catalog.normalize_unit(None, "dona") == "dona"
    assert catalog.normalize_unit("L") == "L"


def test_converts_only_compatible_dimensions():
    assert catalog.convert_quantity(1500, "g", "kg") == pytest.approx(1.5)
    assert catalog.convert_quantity(2, "L", "ml") == pytest.approx(2000)
    assert catalog.convert_quantity(250, "cm", "m") == pytest.approx(2.5)
    with pytest.raises(ValueError):
        catalog.convert_quantity(1, "L", "kg")
    with pytest.raises(ValueError):
        catalog.convert_quantity(1, "dona", "juft")


def test_numeric_and_alpha_sizes_are_preserved_as_text():
    assert catalog.normalize_variant_value(40) == "40"
    assert catalog.normalize_variant_value("L") == "L"
    assert catalog.variant_label("Qora", 40) == "Qora / 40"


def test_variant_row_keeps_legacy_sku_level_fields():
    product = {"sku": "SH-01-BLK-40", "name": "Krossovka", "quantity": 3, "unit": "juft"}
    row = catalog.attach_variant(product, parent_sku="SH-01", color="Qora", size=40)
    assert row["sku"] == "SH-01-BLK-40"
    assert row["quantity"] == 3
    assert row["parent_sku"] == "SH-01"
    assert row["variant_color"] == "Qora"
    assert row["variant_size"] == "40"
    assert row["variant_label"] == "Qora / 40"
