"""Retail clothing domain operations.

Pure snapshot mutations for the phone-first clothing pilot. HTTP authentication,
tenant authorization, CAS persistence and idempotency are enforced by callers.
All operations validate a deep-copied candidate and only publish changes after
the complete transaction passes validation.
"""
from __future__ import annotations

import copy
import math
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import supply_chain_catalog as catalog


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
    if candidate.get("business_profile") != "retail_clothing":
        raise ValueError("Retail Clothing profili yoqilmagan.")
    if not (isinstance(candidate.get("opening_inventory"), dict)
            and candidate["opening_inventory"].get("status") == "applied"):
        raise ValueError("Avval boshlang'ich inventarizatsiyani tasdiqlang.")
    sale_id = str(payload.get("sale_id") or uuid.uuid4().hex).strip()
    if not sale_id or len(sale_id) > 128:
        raise ValueError("Sotuv identifikatori noto'g'ri.")
    if any(str(row.get("id")) == sale_id for row in candidate["sales"] if isinstance(row, dict)):
        raise ValueError("Bu sotuv allaqachon qayd qilingan.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise ValueError("Sotuvda 1 dan 100 tagacha mahsulot bo'lishi kerak.")
    retail_products = {key: product for key, product in candidate["products"].items()
                       if isinstance(product, dict) and product.get("retail_item") is True}
    lookup = _sku_lookup(retail_products)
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
        if product.get("retail_item") is not True:
            raise ValueError(f"Bu mahsulot Retail Clothing katalogiga kiritilmagan: {sku}.")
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
    if candidate.get("business_profile") != "retail_clothing":
        raise ValueError("Retail Clothing profili yoqilmagan.")
    opening_record = candidate.get("opening_inventory")
    if isinstance(opening_record, dict) and opening_record.get("status") == "applied":
        raise ValueError("Boshlang'ich inventarizatsiya avval qo'llangan.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ValueError("Inventarizatsiya uchun mahsulotlar kiritilmagan.")
    retail_products = {key: product for key, product in candidate["products"].items()
                       if isinstance(product, dict) and product.get("retail_item") is True
                       and product.get("archived") is not True and product.get("is_active") is not False}
    lookup = _sku_lookup(retail_products)
    seen = set()
    normalized = []
    for row in lines:
        if not isinstance(row, dict):
            raise ValueError("Inventarizatsiya qatori noto'g'ri.")
        sku = row.get("sku")
        if not isinstance(sku, str) or not sku.strip():
            raise ValueError("SKU kiritilmagan.")
        key = lookup.get(sku.strip().casefold())
        if key is None or key not in retail_products:
            raise ValueError(f"Retail Clothing mahsuloti topilmadi: {sku}.")
        if key in seen:
            raise ValueError(f"SKU takrorlangan: {sku}.")
        seen.add(key)
        qty = row.get("counted_quantity")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
            raise ValueError("Sanalgan qoldiq manfiy bo'lmagan butun son bo'lishi kerak.")
        normalized.append((key, str(candidate["products"][key].get("sku") or key), qty))
    expected_keys = set(retail_products.keys())
    if seen != expected_keys:
        missing = sorted(str(retail_products[key].get("sku") or key)
                         for key in expected_keys - seen)
        raise ValueError("Boshlang'ich inventarizatsiyada barcha SKU variantlari sanalishi kerak. Yetishmayapti: "
                         + ", ".join(missing[:10]))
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



def apply_stocktake(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Apply a partial physical stock count to selected Retail SKU variants."""
    if not isinstance(payload, dict):
        raise ValueError("Inventarizatsiya ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    if candidate.get("business_profile") != "retail_clothing":
        raise ValueError("Retail Clothing profili yoqilmagan.")
    if not (isinstance(candidate.get("opening_inventory"), dict)
            and candidate["opening_inventory"].get("status") == "applied"):
        raise ValueError("Avval boshlang'ich inventarizatsiyani tasdiqlang.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise ValueError("Inventarizatsiyada 1 dan 100 tagacha variant bo'lishi kerak.")
    retail_products = {key: product for key, product in candidate["products"].items()
                       if isinstance(product, dict) and product.get("retail_item") is True
                       and product.get("archived") is not True and product.get("is_active") is not False}
    lookup = _sku_lookup(retail_products)
    normalized, seen = [], set()
    for row in lines:
        if not isinstance(row, dict):
            raise ValueError("Inventarizatsiya qatori noto'g'ri.")
        sku = row.get("sku")
        if not isinstance(sku, str) or not sku.strip():
            raise ValueError("SKU kiritilmagan.")
        key = lookup.get(sku.strip().casefold())
        if key is None:
            raise ValueError(f"Retail varianti topilmadi: {sku}.")
        if key in seen:
            raise ValueError(f"SKU takrorlangan: {sku}.")
        seen.add(key)
        qty = row.get("counted_quantity")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
            raise ValueError("Sanalgan qoldiq manfiy bo'lmagan butun son bo'lishi kerak.")
        normalized.append((key, str(retail_products[key].get("sku") or key), qty))
    stamp = _now()
    results = []
    for key, sku, counted in normalized:
        product = candidate["products"][key]
        before = _product_quantity(product)
        diff = counted - before
        product["quantity"] = counted
        product["updated_at"] = stamp
        if diff:
            candidate["movements"].append({
                "id": uuid.uuid4().hex, "sku": sku,
                "type": "in" if diff > 0 else "out", "quantity": abs(diff),
                "note": "Jismoniy inventarizatsiya tuzatishi",
                "source": "retail_stocktake", "actor": str(actor_id)[:128],
                "created_at": stamp,
            })
        results.append({"sku": sku, "system_quantity": before,
                        "counted_quantity": counted, "difference": diff})
    snapshot.clear()
    snapshot.update(candidate)
    return {"counted_variants": len(results), "lines": results, "created_at": stamp}


def apply_stock_in(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Receive new clothing stock and update moving-average unit cost."""
    if not isinstance(payload, dict):
        raise ValueError("Kirim ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    if candidate.get("business_profile") != "retail_clothing":
        raise ValueError("Retail Clothing profili yoqilmagan.")
    if not (isinstance(candidate.get("opening_inventory"), dict)
            and candidate["opening_inventory"].get("status") == "applied"):
        raise ValueError("Avval boshlang'ich inventarizatsiyani tasdiqlang.")
    lines = payload.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise ValueError("Kirimda 1 dan 100 tagacha mahsulot bo'lishi kerak.")
    retail_products = {key: product for key, product in candidate["products"].items()
                       if isinstance(product, dict) and product.get("retail_item") is True
                       and product.get("archived") is not True and product.get("is_active") is not False}
    lookup = _sku_lookup(retail_products)
    seen = set()
    normalized = []
    note = str(payload.get("note") or "Yangi kirim").strip()
    if len(note) > 120:
        raise ValueError("Kirim izohi 120 belgidan oshmasligi kerak.")
    for row in lines:
        if not isinstance(row, dict):
            raise ValueError("Kirim qatori noto'g'ri.")
        sku = row.get("sku")
        if not isinstance(sku, str) or not sku.strip():
            raise ValueError("SKU kiritilmagan.")
        key = lookup.get(sku.strip().casefold())
        if key is None:
            raise ValueError(f"Retail mahsuloti topilmadi: {sku}.")
        if key in seen:
            raise ValueError("Bir SKU kirimda takrorlangan; miqdorni bitta qatorga jamlang.")
        seen.add(key)
        qty = _quantity(row.get("quantity"), "Kirim miqdori")
        cost = None if row.get("unit_cost") in (None, "") else _money(row.get("unit_cost"), "Yangi tannarx")
        normalized.append((key, str(retail_products[key].get("sku") or key), qty, cost))
    stamp = _now()
    received = []
    for key, sku, qty, cost in normalized:
        product = candidate["products"][key]
        if product.get("archived") is True or product.get("is_active") is False:
            raise ValueError(f"Mahsulot faol emas: {sku}.")
        old_qty = _product_quantity(product)
        new_qty = old_qty + qty
        if cost is not None:
            old_cost = product.get("unit_cost")
            if old_cost in (None, ""):
                if old_qty == 0:
                    product["unit_cost"] = cost
            else:
                old_cost_value = _money(old_cost, "Amaldagi tannarx")
                weighted = (Decimal(old_qty) * Decimal(old_cost_value) + Decimal(qty) * Decimal(cost)) / Decimal(new_qty)
                product["unit_cost"] = int(weighted.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        product["quantity"] = new_qty
        product["updated_at"] = stamp
        movement = {
            "id": uuid.uuid4().hex, "sku": sku, "type": "in", "quantity": qty,
            "note": note, "source": "retail_stock_in", "unit_cost": cost,
            "actor": str(actor_id)[:128], "created_at": stamp,
        }
        candidate["movements"].append(movement)
        received.append({"sku": sku, "quantity": qty, "new_quantity": new_qty,
                         "unit_cost": product.get("unit_cost"), "purchase_unit_cost": cost})
    snapshot.clear()
    snapshot.update(candidate)
    return {"currency": "UZS", "received": received, "created_at": stamp}



def apply_return(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Return sold items; only resalable units increase available stock."""
    if not isinstance(payload, dict):
        raise ValueError("Qaytarish ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    if candidate.get("business_profile") != "retail_clothing":
        raise ValueError("Retail Clothing profili yoqilmagan.")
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
        if not isinstance(prior, dict) or str(prior.get("sale_id")) != sale_id:
            continue
        for line in prior.get("lines", []):
            if isinstance(line, dict):
                line_id = line.get("sale_line_id")
                returned_by_line[line_id] = returned_by_line.get(line_id, 0) + int(line.get("quantity", 0))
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
        retail_skus = {str(p.get("sku") or k).casefold() for k, p in candidate["products"].items()
                       if isinstance(p, dict) and p.get("retail_item") is True}
        if str(line.get("sku") or "").casefold() not in retail_skus:
            raise ValueError("Bu sotuv qatori Retail Clothing mahsulotiga tegishli emas.")
        seen.add(line_id)
        qty = _quantity(row.get("quantity"), "Qaytarish miqdori")
        remaining = int(line["quantity"]) - returned_by_line.get(line_id, 0)
        if qty > remaining:
            raise ValueError(f"Qaytarish miqdori oshib ketdi. Qolgan limit: {remaining}.")
        normalized.append({"sale_line_id": line_id, "sku": line["sku"], "quantity": qty})
    retail_products = {key: product for key, product in candidate["products"].items()
                       if isinstance(product, dict) and product.get("retail_item") is True}
    retail_sku_keys = {str(product.get("sku") or key).casefold(): key
                       for key, product in retail_products.items()}
    if any(line["sku"].casefold() not in retail_sku_keys for line in normalized):
        raise ValueError("Qaytarilayotgan mahsulot Retail katalogida topilmadi.")
    stamp = _now()
    return_id = uuid.uuid4().hex
    for line in normalized:
        if condition == "resalable":
            key = retail_sku_keys.get(line["sku"].casefold())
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



def set_retail_profile(snapshot: dict, enabled: bool, actor_id: str = "") -> dict:
    """Enable the isolated retail-clothing profile for one tenant snapshot."""
    if not isinstance(enabled, bool):
        raise ValueError("Retail profil holati noto'g'ri.")
    candidate = _base(snapshot)
    has_retail_products = any(isinstance(p, dict) and p.get("retail_item") is True
                              for p in candidate["products"].values())
    has_activity = bool(has_retail_products or candidate.get("sales") or candidate.get("returns")
                        or candidate.get("opening_inventory"))
    if not enabled and has_activity:
        raise ValueError("Savdo yoki inventarizatsiya boshlanganidan keyin Retail profilini o'chirib bo'lmaydi.")
    candidate["business_profile"] = "retail_clothing" if enabled else None
    candidate["business_profile_updated_at"] = _now()
    candidate["business_profile_updated_by"] = str(actor_id)[:128]
    snapshot.clear()
    snapshot.update(candidate)
    return {"business_profile": candidate["business_profile"], "currency": "UZS"}


def apply_product_create(snapshot: dict, payload: dict, actor_id: str = "") -> dict:
    """Create one SKU or an atomic set of color/size SKU variants."""
    if not isinstance(payload, dict):
        raise ValueError("Mahsulot ma'lumoti noto'g'ri.")
    candidate = _base(snapshot)
    if candidate.get("business_profile") != "retail_clothing":
        raise ValueError("Avval Retail Clothing profilini yoqing.")
    variants = payload.get("variants")
    if variants is not None:
        if not isinstance(variants, list) or not 1 <= len(variants) <= 100:
            raise ValueError("Bir mahsulotda 1 dan 100 tagacha rang/o‘lcham varianti bo‘lishi kerak.")
        common = {key: value for key, value in payload.items() if key not in {"variants", "sku", "color", "size", "variant_color", "variant_size"}}
        created = []
        for variant in variants:
            if not isinstance(variant, dict):
                raise ValueError("Variant qatori noto‘g‘ri.")
            one = dict(common)
            one.update({
                "sku": variant.get("sku"),
                "color": variant.get("color", variant.get("variant_color")),
                "size": variant.get("size", variant.get("variant_size")),
                "initial_quantity": variant.get("quantity", variant.get("initial_quantity", 0)),
                "_defer_opening_apply": True,
            })
            created.append(apply_product_create(candidate, one, actor_id))
        opening_applied = isinstance(candidate.get("opening_inventory"), dict) and candidate["opening_inventory"].get("status") == "applied"
        if not opening_applied:
            retail_rows = [p for p in candidate["products"].values()
                           if isinstance(p, dict) and p.get("retail_item") is True]
            stamp = _now()
            candidate["opening_inventory"] = {
                "status": "applied", "currency": "UZS", "applied_at": stamp,
                "actor": str(actor_id)[:128],
                "lines": [{"sku": str(p.get("sku") or ""), "counted_quantity": _product_quantity(p)}
                          for p in retail_rows],
                "source": "product_creation",
            }
        snapshot.clear()
        snapshot.update(candidate)
        return {"parent_sku": created[0]["parent_sku"], "name": created[0]["name"],
                "created_variants": created, "variant_count": len(created)}
    sku = str(payload.get("sku") or "").strip()
    name = str(payload.get("name") or "").strip()
    if not sku or len(sku) > 80 or not re.fullmatch(r"[A-Za-z0-9._/-]+", sku):
        raise ValueError("SKU 1–80 belgi va faqat lotin harflari, raqam, nuqta, chiziq yoki / dan iborat bo'lishi kerak.")
    if not name or len(name) > 160:
        raise ValueError("Mahsulot nomi 1–160 belgi bo'lishi kerak.")
    lookup = _sku_lookup(candidate["products"])
    if sku.casefold() in lookup:
        raise ValueError("Bu SKU avval mavjud.")
    color = catalog.normalize_variant_value(payload.get("variant_color", payload.get("color")))
    size = catalog.normalize_variant_value(payload.get("variant_size", payload.get("size")))
    parent_sku = str(payload.get("parent_sku") or sku).strip()
    if not parent_sku or len(parent_sku) > 80:
        raise ValueError("Asosiy mahsulot SKU kodi noto'g'ri.")
    for existing in candidate["products"].values():
        if (existing.get("retail_item") is True
                and str(existing.get("parent_sku") or existing.get("sku") or "").casefold() == parent_sku.casefold()
                and catalog.normalize_variant_value(existing.get("variant_color")) == color
                and catalog.normalize_variant_value(existing.get("variant_size")) == size):
            raise ValueError("Bu rang va o'lcham kombinatsiyasi allaqachon mavjud.")
    unit = catalog.normalize_unit(payload.get("unit"), "dona")
    if unit not in {"dona", "juft"}:
        raise ValueError("Kiyim uchun birlik dona yoki juft bo'lishi kerak.")
    unit_cost = None if payload.get("unit_cost") in (None, "") else _money(payload.get("unit_cost"), "Tannarx")
    selling_price = None if payload.get("selling_price") in (None, "") else _money(payload.get("selling_price"), "Sotuv narxi")
    reorder_point = payload.get("reorder_point", 0)
    if isinstance(reorder_point, bool) or not isinstance(reorder_point, int) or reorder_point < 0:
        raise ValueError("Minimal qoldiq manfiy bo'lmagan butun son bo'lishi kerak.")
    initial_quantity = payload.get("initial_quantity", payload.get("quantity", 0))
    if isinstance(initial_quantity, bool) or not isinstance(initial_quantity, int) or initial_quantity < 0:
        raise ValueError("Boshlang‘ich son manfiy bo‘lmagan butun son bo‘lishi kerak.")
    product = {
        "sku": sku, "name": name, "quantity": initial_quantity, "unit": unit,
        "unit_cost": unit_cost, "selling_price": selling_price,
        "reorder_point": reorder_point, "created_at": _now(),
        "created_by": str(actor_id)[:128], "is_active": True, "retail_item": True,
    }
    product = catalog.attach_variant(product, parent_sku=parent_sku, color=color, size=size)
    candidate["products"][sku] = product
    opening_applied = isinstance(candidate.get("opening_inventory"), dict) and candidate["opening_inventory"].get("status") == "applied"
    if initial_quantity > 0 and opening_applied:
        candidate["movements"].append({
            "id": uuid.uuid4().hex, "sku": sku, "type": "in", "quantity": initial_quantity,
            "note": "Mahsulot qo‘shishda boshlang‘ich qoldiq", "source": "retail_initial_stock",
            "actor": str(actor_id)[:128], "created_at": _now(),
        })
    elif initial_quantity > 0 and not payload.get("_defer_opening_apply"):
        stamp = _now()
        retail_rows = [p for p in candidate["products"].values()
                       if isinstance(p, dict) and p.get("retail_item") is True]
        candidate["opening_inventory"] = {
            "status": "applied", "currency": "UZS", "applied_at": stamp,
            "actor": str(actor_id)[:128], "source": "product_creation",
            "lines": [{"sku": str(p.get("sku") or ""), "counted_quantity": _product_quantity(p)}
                      for p in retail_rows],
        }
    snapshot.clear()
    snapshot.update(candidate)
    return {
        "sku": sku, "name": name, "parent_sku": parent_sku,
        "variant_color": color, "variant_size": size,
        "variant_label": product.get("variant_label", ""),
        "quantity": 0, "unit": unit,
    }


def list_catalog(snapshot: dict) -> dict:
    """Return an allow-listed, phone-friendly catalog response."""
    data = snapshot if isinstance(snapshot, dict) else {}
    products = data.get("products") if isinstance(data.get("products"), dict) else {}
    rows = []
    for key, product in products.items():
        if (not isinstance(product, dict) or product.get("retail_item") is not True
                or product.get("archived") is True or product.get("is_active") is False):
            continue
        rows.append({
            "sku": str(product.get("sku") or key),
            "name": str(product.get("name") or key),
            "parent_sku": str(product.get("parent_sku") or product.get("sku") or key),
            "variant_color": catalog.normalize_variant_value(product.get("variant_color")),
            "variant_size": catalog.normalize_variant_value(product.get("variant_size")),
            "variant_label": str(product.get("variant_label") or catalog.variant_label(
                product.get("variant_color"), product.get("variant_size"))),
            "quantity": _product_quantity(product),
            "unit": str(product.get("unit") or "dona"),
            "unit_cost": product.get("unit_cost"),
            "selling_price": product.get("selling_price"),
            "reorder_point": product.get("reorder_point", 0),
        })
    rows.sort(key=lambda row: (row["name"].casefold(), row["parent_sku"].casefold(),
                               str(row["variant_color"] or "").casefold(),
                               str(row["variant_size"] or "").casefold(), row["sku"].casefold()))
    returned_by_line = {}
    returns = data.get("returns") if isinstance(data.get("returns"), list) else []
    for prior in returns:
        if not isinstance(prior, dict):
            continue
        for returned_line in prior.get("lines", []):
            if isinstance(returned_line, dict):
                line_id = str(returned_line.get("sale_line_id") or "")
                returned_by_line[line_id] = returned_by_line.get(line_id, 0) + int(returned_line.get("quantity", 0))
    retail_skus = {row["sku"].casefold() for row in rows}
    sales = data.get("sales") if isinstance(data.get("sales"), list) else []
    recent_sales = []
    for sale in sorted((x for x in sales if isinstance(x, dict) and x.get("status") == "completed"),
                       key=lambda x: str(x.get("created_at") or ""), reverse=True)[:20]:
        sale_lines = []
        for line in sale.get("lines", []):
            if not isinstance(line, dict) or str(line.get("sku") or "").casefold() not in retail_skus:
                continue
            line_id = str(line.get("id") or "")
            quantity = int(line.get("quantity", 0))
            returned = returned_by_line.get(line_id, 0)
            sale_lines.append({
                "sale_line_id": line_id, "sku": str(line.get("sku") or ""),
                "product_name": str(line.get("product_name") or line.get("sku") or ""),
                "variant_color": str(line.get("variant_color") or ""),
                "variant_size": str(line.get("variant_size") or ""),
                "quantity": quantity, "returned_quantity": returned,
                "returnable_quantity": max(0, quantity - returned),
                "unit_price": line.get("unit_price"), "line_total": line.get("line_total"),
            })
        recent_sales.append({
            "id": str(sale.get("id") or ""),
            "created_at": str(sale.get("created_at") or ""),
            "total": sale.get("total", 0),
            "currency": "UZS",
            "lines": sale_lines,
        })
    # Group SKU variants under one parent model without changing stored product rows.
    grouped_map = {}
    for row in rows:
        parent = row["parent_sku"] or row["sku"]
        group = grouped_map.setdefault(parent, {
            "parent_sku": parent, "name": row["name"], "variants": [],
            "total_quantity": 0, "low_count": 0, "empty_count": 0,
            "stock_cost_value": 0, "stock_retail_value": 0,
            "cost_known_units": 0, "price_known_units": 0,
        })
        group["variants"].append(row)
        qty = row["quantity"]
        group["total_quantity"] += qty
        threshold = row["reorder_point"] if isinstance(row["reorder_point"], int) and row["reorder_point"] > 0 else 2
        if qty == 0:
            group["empty_count"] += 1
        elif qty <= threshold:
            group["low_count"] += 1
        if row["unit_cost"] is not None:
            try:
                group["stock_cost_value"] += qty * _money(row["unit_cost"], "Tannarx")
                group["cost_known_units"] += qty
            except ValueError:
                pass
        if row["selling_price"] is not None:
            try:
                group["stock_retail_value"] += qty * _money(row["selling_price"], "Sotuv narxi")
                group["price_known_units"] += qty
            except ValueError:
                pass
    grouped = sorted(grouped_map.values(), key=lambda x: (x["name"].casefold(), x["parent_sku"].casefold()))
    for group in grouped:
        group["variant_count"] = len(group["variants"])
        group["colors"] = sorted({x["variant_color"] for x in group["variants"] if x["variant_color"]})
        group["sizes"] = sorted({x["variant_size"] for x in group["variants"] if x["variant_size"]})

    retail_sku_map = {row["sku"].casefold(): row for row in rows}
    recent_movements = []
    movements = data.get("movements") if isinstance(data.get("movements"), list) else []
    for movement in sorted((x for x in movements if isinstance(x, dict)
                            and str(x.get("sku") or "").casefold() in retail_sku_map),
                           key=lambda x: str(x.get("created_at") or ""), reverse=True)[:60]:
        item = retail_sku_map[str(movement.get("sku") or "").casefold()]
        recent_movements.append({
            "id": str(movement.get("id") or ""),
            "sku": item["sku"], "product_name": item["name"],
            "variant_color": item["variant_color"], "variant_size": item["variant_size"],
            "type": str(movement.get("type") or ""),
            "source": str(movement.get("source") or ""),
            "quantity": movement.get("quantity", 0),
            "note": str(movement.get("note") or ""),
            "created_at": str(movement.get("created_at") or ""),
        })

    low_items = []
    for row in rows:
        threshold = row["reorder_point"] if isinstance(row["reorder_point"], int) and row["reorder_point"] > 0 else 2
        if row["quantity"] <= threshold:
            low_items.append({**row, "stock_status": "empty" if row["quantity"] == 0 else "low"})
    analytics = {
        "stock_cost_value": sum(g["stock_cost_value"] for g in grouped),
        "stock_retail_value": sum(g["stock_retail_value"] for g in grouped),
        "cost_known_units": sum(g["cost_known_units"] for g in grouped),
        "price_known_units": sum(g["price_known_units"] for g in grouped),
        "total_units": sum(row["quantity"] for row in rows),
        "variant_count": len(rows),
        "low_count": sum(1 for row in rows if row["quantity"] > 0 and row["quantity"] <= (row["reorder_point"] if isinstance(row["reorder_point"], int) and row["reorder_point"] > 0 else 2)),
        "empty_count": sum(1 for row in rows if row["quantity"] == 0),
    }
    return {
        "business_profile": data.get("business_profile"),
        "profile_enabled": data.get("business_profile") == "retail_clothing",
        "opening_inventory_applied": isinstance(data.get("opening_inventory"), dict) and data["opening_inventory"].get("status") == "applied",
        "currency": "UZS",
        "items": rows,
        "groups": grouped,
        "count": len(rows),
        "alerts": low_items,
        "analytics": analytics,
        "recent_movements": recent_movements,
        "recent_sales": recent_sales,
    }
