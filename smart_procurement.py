"""Evidence-based purchase planning for Navyblue.

A recommendation is emitted only when demand history, lead time, safety stock,
supplier assignment and unit cost are sufficiently evidenced. Draft POs are
never treated as confirmed inbound supply.
"""
from __future__ import annotations

import math
from collections import defaultdict


def _number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _supplier_for(sku, product, suppliers, orders):
    linked_id = str(product.get("supplier_id") or "").strip()
    if linked_id:
        candidate = suppliers.get(linked_id)
        return candidate if isinstance(candidate, dict) else None
    linked = {
        str(order.get("supplier_id") or "")
        for order in orders
        if isinstance(order, dict) and str(order.get("sku")) == str(sku)
        and str(order.get("status") or "").lower() in {"draft", "ordered", "received"}
        and order.get("supplier_id")
    }
    if len(linked) == 1:
        candidate = suppliers.get(next(iter(linked)))
        if isinstance(candidate, dict):
            return candidate
    if not linked and len(suppliers) == 1:
        candidate = next(iter(suppliers.values()))
        if isinstance(candidate, dict):
            return candidate
    return None


def _confirmed_inbound(orders, sku):
    total = 0.0
    for order in orders:
        if not isinstance(order, dict) or str(order.get("sku")) != str(sku):
            continue
        if str(order.get("status") or "").lower() != "ordered":
            continue
        qty = _number(order.get("quantity"))
        if qty is not None and qty > 0:
            total += qty
    return total


def build_purchase_plan(snapshot):
    """Return SKU-level calculations and blockers without mutating the snapshot."""
    data = snapshot if isinstance(snapshot, dict) else {}
    products = data.get("products") if isinstance(data.get("products"), dict) else {}
    suppliers = data.get("suppliers") if isinstance(data.get("suppliers"), dict) else {}
    orders = data.get("orders") if isinstance(data.get("orders"), list) else []
    history = data.get("demand_history") if isinstance(data.get("demand_history"), list) else []

    by_sku = defaultdict(dict)
    for row in history:
        if not isinstance(row, dict):
            continue
        sku = str(row.get("sku") or "")
        month = str(row.get("month") or "")
        qty = _number(row.get("quantity"))
        if sku and len(month) == 7 and month[4:5] == "-" and month[:4].isdigit() and month[5:].isdigit() and qty is not None and qty >= 0:
            by_sku[sku][month] = qty

    results = []
    for sku, product in products.items():
        if not isinstance(product, dict):
            continue
        calculation_gaps = []
        setup_gaps = []
        months = sorted(by_sku.get(str(sku), {}).items())[-6:]
        if len(months) < 3:
            calculation_gaps.append("kamida 3 oylik talab tarixi kerak")
            monthly_demand = None
        else:
            weights = list(range(1, len(months) + 1))
            monthly_demand = sum(qty * weight for (_, qty), weight in zip(months, weights)) / sum(weights)
        daily_demand = monthly_demand / 30.0 if monthly_demand is not None else None

        supplier = _supplier_for(sku, product, suppliers, orders)
        lead = _number(supplier.get("lead_time_days")) if supplier else None
        if lead is None or lead <= 0:
            calculation_gaps.append("yetkazib beruvchining yetkazish muddati kiritilishi kerak")

        safety = _number(product.get("safety_stock")) if "safety_stock" in product else None
        if safety is None or safety < 0:
            calculation_gaps.append("xavfsizlik zaxirasi alohida kiritilishi kerak")

        stock = _number(product.get("quantity"))
        if stock is None or stock < 0:
            calculation_gaps.append("ombordagi qoldiq noto‘g‘ri yoki mavjud emas")

        if supplier is None or not supplier.get("id"):
            setup_gaps.append("asosiy yetkazib beruvchi aniq belgilanmagan")
        cost = _number(product.get("unit_cost"))
        if cost is None or cost <= 0:
            setup_gaps.append("mahsulotning birlik tannarxi kiritilishi kerak")

        inbound = _confirmed_inbound(orders, sku)
        draft_inbound = sum(
            (_number(o.get("quantity")) or 0) for o in orders
            if isinstance(o, dict) and str(o.get("sku")) == str(sku)
            and str(o.get("status") or "").lower() == "draft"
            and (_number(o.get("quantity")) or 0) > 0
        )
        row = {
            "sku": str(sku),
            "name": str(product.get("name") or sku),
            "unit": str(product.get("unit") or "dona"),
            "status": "blocked" if calculation_gaps else "needs_setup",
            "reasons": calculation_gaps + setup_gaps,
            "calculation_gaps": calculation_gaps,
            "setup_gaps": setup_gaps,
            "months_used": [month for month, _ in months],
            "monthly_demand": round(monthly_demand, 4) if monthly_demand is not None else None,
            "daily_demand": round(daily_demand, 6) if daily_demand is not None else None,
            "lead_time_days": lead,
            "safety_stock": safety,
            "stock": stock,
            "confirmed_inbound": round(inbound, 4),
            "draft_inbound_excluded": round(draft_inbound, 4),
            "unit_cost": cost,
            "supplier_id": str(supplier.get("id") or "") if supplier else "",
            "supplier_name": str(supplier.get("name") or "") if supplier else "",
        }
        if not calculation_gaps:
            lead_demand = daily_demand * lead
            target_stock = lead_demand + safety
            position = stock + inbound
            qty = max(0.0, target_stock - position)
            row.update({
                "lead_time_demand": round(lead_demand, 4),
                "target_stock": round(target_stock, 4),
                "inventory_position": round(position, 4),
                "purchase_quantity": round(qty, 4),
                "estimated_total": round(qty * cost, 2) if cost is not None and cost > 0 else None,
                "status": "covered" if qty <= 0 else ("needs_setup" if setup_gaps else "ready"),
            })
        results.append(row)

    ready = [row for row in results if row["status"] == "ready"]
    return {
        "method": "weighted_recent_monthly_demand",
        "ready_count": len(ready),
        "blocked_count": sum(row["status"] == "blocked" for row in results),
        "needs_setup_count": sum(row["status"] == "needs_setup" for row in results),
        "covered_count": sum(row["status"] == "covered" for row in results),
        "estimated_purchase_value": round(sum(row.get("estimated_total") or 0 for row in ready), 2),
        "items": results,
        "rules": [
            "Faqat status=ordered bo‘lgan xarid buyurtmalari tasdiqlangan kirim sifatida hisoblanadi.",
            "Draft/qoralama buyurtmalar inbound zaxiradan chiqarilmaydi.",
            "Aniq miqdor uchun kamida 3 oylik talab tarixi, yetkazish muddati va alohida xavfsizlik zaxirasi kerak.",
            "Bu reja tavsiya; buyurtma foydalanuvchi tasdiqlamaguncha yaratilmaydi yoki yuborilmaydi.",
        ],
    }
