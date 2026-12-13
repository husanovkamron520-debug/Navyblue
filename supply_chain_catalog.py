"""Flexible product units and variant metadata for Navyblue.

Units are explicit inventory units; variant sizes are independent text values.
In particular, "L" as a size is never interpreted as litres unless supplied
in the unit field or as an explicit quantity suffix.
"""
from __future__ import annotations

import re
from typing import Any

_UNIT_ALIASES = {
    "kg": "kg", "kilo": "kg", "kilogram": "kg", "kilogramm": "kg",
    "g": "g", "gr": "g", "gram": "g", "gramm": "g",
    "t": "t", "ton": "t", "tonna": "t", "tonne": "t",
    "l": "L", "lt": "L", "litr": "L", "litre": "L", "liter": "L",
    "ml": "ml",
    "m": "m", "metr": "m", "meter": "m",
    "cm": "cm", "mm": "mm", "km": "km",
    "dona": "dona", "ta": "dona", "sht": "dona", "pcs": "dona", "pc": "dona",
    "juft": "juft", "pair": "juft",
    "quti": "quti", "box": "quti",
    "paket": "paket", "pack": "paket",
    "rulon": "rulon", "roll": "rulon",
    "pachka": "pachka", "qop": "qop", "bochka": "bochka", "palet": "palet",
}
_UNIT_DIMENSIONS = {
    "kg": ("mass", 1.0), "g": ("mass", 0.001), "t": ("mass", 1000.0),
    "L": ("volume", 1.0), "ml": ("volume", 0.001),
    "m": ("length", 1.0), "cm": ("length", 0.01), "mm": ("length", 0.001),
    "km": ("length", 1000.0),
}


def normalize_unit(value: Any, default: str | None = None) -> str | None:
    """Normalize an explicitly supplied unit; never infer it from product name."""
    if value is None or not str(value).strip():
        return default
    raw = re.sub(r"\s+", " ", str(value)).strip()
    key = raw.casefold().replace("ё", "е")
    return _UNIT_ALIASES.get(key, raw)


def convert_quantity(quantity: float, source_unit: str, target_unit: str) -> float:
    """Convert only within known physical dimensions; reject incompatible units."""
    source = normalize_unit(source_unit)
    target = normalize_unit(target_unit)
    if source == target:
        return float(quantity)
    src = _UNIT_DIMENSIONS.get(source)
    dst = _UNIT_DIMENSIONS.get(target)
    if not src or not dst or src[0] != dst[0]:
        raise ValueError(f"birlik mos emas: «{source_unit}» dan «{target_unit}» ga aylantirib bo'lmaydi.")
    return float(quantity) * src[1] / dst[1]


def normalize_variant_value(value: Any) -> str | None:
    """Keep size values as text so numeric sizes (40/41) and alpha sizes (M/L) survive."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def variant_label(color: Any = None, size: Any = None) -> str:
    parts = [x for x in (normalize_variant_value(color), normalize_variant_value(size)) if x]
    return " / ".join(parts)


def variant_sku_suffix(color: Any = None, size: Any = None) -> str:
    """Stable readable SKU suffix; numeric sizes remain numeric."""
    def slug(value: Any) -> str:
        text = normalize_variant_value(value)
        if not text:
            return ""
        text = re.sub(r"[^0-9A-Za-zА-Яа-яЎўҚқҒғҲҳ]+", "-", text).strip("-")
        return text.upper()
    return "-".join(x for x in (slug(color), slug(size)) if x)


def attach_variant(product: dict[str, Any], *, parent_sku: str,
                   color: Any = None, size: Any = None) -> dict[str, Any]:
    """Return a SKU-level product row compatible with existing inventory calculations."""
    result = dict(product)
    result["parent_sku"] = str(parent_sku)
    result["variant_color"] = normalize_variant_value(color)
    result["variant_size"] = normalize_variant_value(size)
    label = variant_label(color, size)
    if label:
        result["variant_label"] = label
    return result
