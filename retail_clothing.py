"""Retail clothing domain operations.

Pure snapshot mutations for the phone-first clothing pilot. HTTP authentication,
tenant authorization, CAS persistence and idempotency are enforced by callers.
All operations validate a deep-copied candidate and only publish changes after
the complete transaction passes validation.
"""
from __future__ import annotations

import copy
import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _money(value, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} noto'g'ri.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} noto'g'ri.") from None
    if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
        raise ValueError(f"{field} manfiy bo'lmagan butun UZS qiymati bo'lishi kerak.")
    return int(amount)


def _quantity(value, field: str = "Miqdor") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} musbat butun son bo'lishi kerak.")
    return value


def _sku_lookup(products: dict) -> dict:
    lookup = {}
    for key, product in products.items():
        if not isinstance(product, dict):
            continue
        sku = str(product.get("sku") or key).strip()
        folded = sku.casefold()
        if folded in lookup:
            raise ValueError("Mahsulot SKU kodlari takrorlangan.")
        lookup[folded] = key
    return lookup


def _product_quantity(product: dict) -> int:
    raw = product.get("quantity", 0)
    if isinstance(raw, bool):
        raise ValueError("Ombor qoldig'i noto'g'ri.")
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Ombor qoldig'i noto'g'ri.") from None
    if not value.is_finite() or value < 0 or value != value.to_integral_value():
        raise ValueError("Kiyim va poyabzal qoldig'i manfiy bo'lmagan butun dona/juft bo'lishi kerak.")
    return int(value)


def _base(snapshot: dict) -> dict:
    if not isinstance(snapshot, dict):
        raise ValueError("Ma'lumotlar snapshoti noto'g'ri.")
    candidate = copy.deepcopy(snapshot)
    if not isinstance(candidate.get("products"), dict):
        raise ValueError("Mahsulotlar ro'yxati noto'g'ri.")
    if not isinstance(candidate.get("movements"), list):
        raise ValueError("Kirim-chiqim tarixi noto'g'ri.")
    for key in ("sales", "returns"):
        if key not in candidate:
            candidate[key] = []
        if not isinstance(candidate[key], list):
            raise ValueError(f"{key} ro'yxati noto'g'ri.")
    return candidate


def apply_sale(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Record a complete sale and decrement exact SKU variants atomically."""
    if not isinstance(payload, dict):
        raise ValueError("Sotuv ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    sale_id = str(payload.get("sale_id") or uuid.uuid4().hex).strip()
    if not sale_id or len(sale_id) > 128:
        raise ValueError("Sotuv identifikatori noto'g'ri.")
    if any(str(row.get("id")) == sale_id for row in candidate["sales"] if isinstance(row, dict)):
        raise ValueError("Bu sotuv allaqachon qayd qilingan.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise ValueError("Sotuvda 1 dan 100 tagacha mahsulot bo'lishi kerak.")
    lookup = _sku_lookup(candidate["products"])
    seen = set()
    sale_lines = []
    subtotal = 0
    stamp = _now()
    for row in lines:
        if not isinstance(row, dict):
            raise ValueError("Sotuv qatori noto'g'ri.")
        sku = row.get("sku")
        if not isinstance(sku, str) or not sku.strip():
            raise ValueError("SKU kiritilmagan.")
        key = lookup.get(sku.strip().casefold())
        if key is None:
            raise ValueError(f"Mahsulot topilmadi: {sku}.")
        if key in seen:
            raise ValueError("Bir SKU bir sotuvda takrorlangan; miqdorni bitta qatorga jamlang.")
        seen.add(key)
        product = candidate["products"][key]
        if product.get("archived") is True or product.get("is_active") is False:
            raise ValueError(f"Mahsulot faol emas: {product.get('name') or sku}.")
        qty = _quantity(row.get("quantity"))
        available = _product_quantity(product)
        if qty > available:
            raise ValueError(f"Omborda yetarli emas: {product.get('name') or sku} — {available} ta bor.")
        price = _money(row.get("unit_price"), "Sotuv narxi")
        line_total = qty * price
        subtotal += line_total
        sale_lines.append({
            "id": uuid.uuid4().hex,
            "sku": str(product.get("sku") or key),
            "product_name": str(product.get("name") or sku)[:200],
            "variant_color": str(product.get("variant_color") or "")[:80],
            "variant_size": str(product.get("variant_size") or "")[:40],
            "quantity": qty,
            "unit": str(product.get("unit") or "dona")[:24],
            "unit_price": price,
            "line_total": line_total,
        })
    discount = _money(payload.get("discount", 0), "Chegirma")
    if discount > subtotal:
        raise ValueError("Chegirma sotuv summasidan oshmasligi kerak.")
    for line in sale_lines:
        product_key = lookup[line["sku"].casefold()]
        product = candidate["products"][product_key]
        product["quantity"] = _product_quantity(product) - line["quantity"]
        product["updated_at"] = stamp
        candidate["movements"].append({
            "id": uuid.uuid4().hex,
            "sku": line["sku"],
            "type": "out",
            "quantity": line["quantity"],
            "note": f"Sotuv {sale_id}",
            "source": "retail_sale",
            "sale_id": sale_id,
            "actor": str(actor_id)[:128],
            "created_at": stamp,
        })
    sale = {
        "id": sale_id,
        "status": "completed",
        "currency": "UZS",
        "subtotal": subtotal,
        "discount": discount,
        "total": subtotal - discount,
        "lines": sale_lines,
        "created_at": stamp,
        "actor": str(actor_id)[:128],
    }
    candidate["sales"].append(sale)
    snapshot.clear()
    snapshot.update(candidate)
    return copy.deepcopy(sale)


def apply_opening_inventory(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Apply the first physical count once; later corrections use stock adjustments."""
    if not isinstance(payload, dict):
        raise ValueError("Inventarizatsiya ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    if candidate.get("opening_inventory") and candidate["opening_inventory"].get("status") == "applied":
        raise ValueError("Boshlang'ich inventarizatsiya avval qo'llangan.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ValueError("Inventarizatsiya uchun mahsulotlar kiritilmagan.")
    lookup = _sku_lookup(candidate["products"])
    seen = set()
    normalized = []
    for row in lines:
        if not isinstance(row, dict):
            raise ValueError("Inventarizatsiya qatori noto'g'ri.")
        sku = row.get("sku")
        if not isinstance(sku, str) or not sku.strip():
            raise ValueError("SKU kiritilmagan.")
        key = lookup.get(sku.strip().casefold())
        if key is None:
            raise ValueError(f"Mahsulot topilmadi: {sku}.")
        if key in seen:
            raise ValueError(f"SKU takrorlangan: {sku}.")
        seen.add(key)
        qty = row.get("counted_quantity")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
            raise ValueError("Sanalgan qoldiq manfiy bo'lmagan butun son bo'lishi kerak.")
        normalized.append((key, str(candidate["products"][key].get("sku") or key), qty))
    stamp = _now()
    movement_rows = []
    for key, sku, qty in normalized:
        product = candidate["products"][key]
        before = _product_quantity(product)
        diff = qty - before
        product["quantity"] = qty
        product["updated_at"] = stamp
        if diff:
            movement_rows.append({
                "id": uuid.uuid4().hex,
                "sku": sku,
                "type": "in" if diff > 0 else "out",
                "quantity": abs(diff),
                "note": "Boshlang'ich inventarizatsiya",
                "source": "opening_inventory",
                "actor": str(actor_id)[:128],
                "created_at": stamp,
            })
    candidate["movements"].extend(movement_rows)
    record = {
        "status": "applied",
        "currency": "UZS",
        "applied_at": stamp,
        "actor": str(actor_id)[:128],
        "lines": [{"sku": sku, "counted_quantity": qty} for _, sku, qty in normalized],
    }
    candidate["opening_inventory"] = record
    snapshot.clear()
    snapshot.update(candidate)
    return copy.deepcopy(record)


def apply_return(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Return sold items; only resalable units increase available stock."""
    if not isinstance(payload, dict):
        raise ValueError("Qaytarish ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    sale_id = str(payload.get("sale_id") or "").strip()
    sale = next((row for row in candidate["sales"]
                 if isinstance(row, dict) and str(row.get("id")) == sale_id), None)
    if sale is None or sale.get("status") != "completed":
        raise ValueError("Asl sotuv topilmadi yoki qaytarish uchun yaroqsiz.")
    condition = payload.get("condition")
    if condition not in ("resalable", "damaged"):
        raise ValueError("Mahsulot holatini tanlang: qayta sotiladi yoki nuqsonli.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise ValueError("Qaytarish qatorlari noto'g'ri.")
    returned_by_line = {}
    for prior in candidate["returns"]:
        if str(prior.get("sale_id")) != sale_id:
            continue
        for line in prior.get("lines", []):
            returned_by_line[line.get("sale_line_id")] = returned_by_line.get(line.get("sale_line_id"), 0) + int(line.get("quantity", 0))
    sale_line_lookup = {str(line.get("id")): line for line in sale.get("lines", [])}
    normalized = []
    seen = set()
    for row in lines:
        if not isinstance(row, dict):
            raise ValueError("Qaytarish qatori noto'g'ri.")
        line_id = str(row.get("sale_line_id") or "")
        line = sale_line_lookup.get(line_id)
        if line is None or line_id in seen:
            raise ValueError("Sotuv qatori topilmadi yoki takrorlangan.")
        seen.add(line_id)
        qty = _quantity(row.get("quantity"), "Qaytarish miqdori")
        remaining = int(line["quantity"]) - returned_by_line.get(line_id, 0)
        if qty > remaining:
            raise ValueError(f"Qaytarish miqdori oshib ketdi. Qolgan limit: {remaining}.")
        normalized.append({"sale_line_id": line_id, "sku": line["sku"], "quantity": qty})
    stamp = _now()
    return_id = uuid.uuid4().hex
    for line in normalized:
        if condition == "resalable":
            key = next((k for k, p in candidate["products"].items()
                        if str(p.get("sku") or k).casefold() == line["sku"].casefold()), None)
            if key is None:
                raise ValueError(f"Qaytarilgan mahsulot omborda topilmadi: {line['sku']}.")
            product = candidate["products"][key]
            product["quantity"] = _product_quantity(product) + line["quantity"]
            product["updated_at"] = stamp
        candidate["movements"].append({
            "id": uuid.uuid4().hex,
            "sku": line["sku"],
            "type": "in" if condition == "resalable" else "return_damaged",
            "quantity": line["quantity"],
            "note": f"Qaytarish {return_id}",
            "source": "retail_return",
            "sale_id": sale_id,
            "return_id": return_id,
            "actor": str(actor_id)[:128],
            "created_at": stamp,
        })
    result = {
        "id": return_id,
        "sale_id": sale_id,
        "condition": condition,
        "lines": normalized,
        "created_at": stamp,
        "actor": str(actor_id)[:128],
    }
    candidate["returns"].append(result)
    snapshot.clear()
    snapshot.update(candidate)
    return copy.deepcopy(result)
