"""Deterministic, evidence-first business brief for the Navyblue AI analyst."""
from __future__ import annotations
import math
from collections import defaultdict

def bounded_model_attempts(models, max_attempts: int = 3) -> list[str]:
    """Return a short, ordered, de-duplicated model fallback list."""
    result, seen = [], set()
    for model in models or []:
        name = str(model or "").strip()
        if name and name not in seen:
            seen.add(name)
            result.append(name)
        if len(result) >= max(1, int(max_attempts)):
            break
    return result


def _num(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None

def _sum_order_qty(orders):
    totals = defaultdict(float)
    for order in orders:
        sku = str(order.get("sku") or "")
        qty = _num(order.get("quantity"))
        if sku and qty is not None and qty >= 0:
            totals[sku] += qty
    return {sku: round(qty, 4) for sku, qty in sorted(totals.items())}

def build_analyst_brief(snapshot: dict) -> dict:
    """Summarize risks and data gaps without inventing unavailable KPIs."""
    data = snapshot if isinstance(snapshot, dict) else {}
    products = data.get("products") if isinstance(data.get("products"), dict) else {}
    orders = data.get("orders") if isinstance(data.get("orders"), list) else []
    suppliers = data.get("suppliers") if isinstance(data.get("suppliers"), dict) else {}
    shipments = data.get("shipments") if isinstance(data.get("shipments"), list) else []
    history = data.get("demand_history") if isinstance(data.get("demand_history"), list) else []
    rows, gaps, low, zero = [], set(), [], []
    total_value, priced = 0.0, 0
    for sku, raw in products.items():
        if not isinstance(raw, dict):
            continue
        qty, cost, reorder = _num(raw.get("quantity")), _num(raw.get("unit_cost")), _num(raw.get("reorder_point"))
        name = str(raw.get("name") or sku)[:100]
        value = qty * cost if qty is not None and qty >= 0 and cost is not None and cost >= 0 else None
        if value is None:
            if cost is None: gaps.add("mahsulot tannarxi")
            if qty is None: gaps.add("mahsulot qoldig‘i")
        else:
            total_value += value
            priced += 1
        if reorder is None:
            gaps.add("qayta buyurtma chegarasi")
        elif qty is not None and qty <= reorder:
            item = {"sku": str(sku), "name": name, "quantity": qty, "reorder_point": reorder}
            if value is not None: item["inventory_value"] = round(value, 2)
            low.append(item)
            if qty == 0: zero.append(item)
        rows.append({"sku": str(sku), "name": name, "value": value})
    low.sort(key=lambda x: (x["quantity"], x["name"].casefold()))
    zero.sort(key=lambda x: x["name"].casefold())
    top_capital = sorted((r for r in rows if r["value"] is not None),
                         key=lambda x: (-x["value"], x["name"].casefold()))[:5]
    open_orders = [o for o in orders if isinstance(o, dict) and str(o.get("status") or "").lower() in {"draft", "ordered"}]
    inbound = [o for o in open_orders if str(o.get("status") or "").lower() == "ordered"]
    draft = [o for o in open_orders if str(o.get("status") or "").lower() == "draft"]
    months_by_sku = defaultdict(set)
    for record in history:
        if not isinstance(record, dict):
            continue
        sku, month, quantity = str(record.get("sku") or ""), str(record.get("month") or ""), _num(record.get("quantity"))
        if sku and len(month) == 7 and month[4:5] == "-" and quantity is not None and quantity >= 0:
            months_by_sku[sku].add(month)
    demand_gap = any(
        isinstance(product, dict)
        and (_num(product.get("annual_demand")) is None or _num(product.get("annual_demand")) <= 0)
        and len(months_by_sku.get(str(sku), set())) < 3
        for sku, product in products.items()
    )
    if demand_gap:
        gaps.add("yillik talab yoki kamida 3 oylik talab tarixi")
    supplier_orders = defaultdict(int)
    for order in open_orders:
        sid = str(order.get("supplier_id") or "")
        if sid: supplier_orders[sid] += 1
    supplier_rows = []
    for sid, supplier in suppliers.items():
        if not isinstance(supplier, dict): continue
        rating, lead = _num(supplier.get("rating")), _num(supplier.get("lead_time_days"))
        supplier_rows.append({"supplier": str(supplier.get("name") or sid)[:100],
                              "open_order_count": supplier_orders.get(str(sid), 0),
                              "rating": rating, "lead_time_days": lead})
        if rating is None: gaps.add("yetkazib beruvchi reytingi")
        if lead is None: gaps.add("yetkazib berish muddati")
    supplier_rows.sort(key=lambda x: (x["rating"] is None, x["rating"] if x["rating"] is not None else 0,
                                      -x["open_order_count"], x["supplier"].casefold()))
    shipment_status = defaultdict(int)
    valid_shipments = [shipment for shipment in shipments if isinstance(shipment, dict)]
    for shipment in valid_shipments:
        shipment_status[str(shipment.get("status") or "noma’lum").lower()] += 1
    if suppliers and not any(isinstance(o, dict) and o.get("expected_date") for o in orders):
        gaps.add("buyurtmalarning kutilgan yetib kelish sanasi")
    if suppliers and not any(isinstance(o, dict) and (o.get("received_at") or o.get("actual_delivery_date")) for o in orders):
        gaps.add("haqiqiy yetkazib berish sanalari")
    risks = []
    if zero: risks.append({"type": "stockout", "severity": "high", "count": len(zero),
                           "evidence": "Qoldig‘i 0 bo‘lgan mahsulotlar mavjud.", "items": zero[:5]})
    if low: risks.append({"type": "low_stock", "severity": "medium", "count": len(low),
                          "evidence": "Qoldiq qayta buyurtma chegarasiga teng yoki undan past.", "items": low[:8]})
    unpriced = max(0, len(rows) - priced)
    if unpriced: risks.append({"type": "inventory_valuation_gap", "severity": "medium", "count": unpriced,
                               "evidence": "Ayrim mahsulotlar qiymati uchun tannarx yoki miqdor yetishmaydi."})
    return {
        "inventory": {"product_count": len(rows), "priced_product_count": priced,
                      "unpriced_or_incomplete_count": unpriced, "known_inventory_value": round(total_value, 2),
                      "low_stock_count": len(low), "zero_stock_count": len(zero), "low_stock_examples": low[:8],
                      "top_capital_items": [{"sku": r["sku"], "name": r["name"], "inventory_value": round(r["value"], 2)}
                                            for r in top_capital]},
        "procurement": {"open_order_count": len(open_orders), "confirmed_inbound_order_count": len(inbound),
                        "draft_order_count": len(draft), "confirmed_inbound_quantity_by_sku": _sum_order_qty(inbound),
                        "draft_quantity_by_sku": _sum_order_qty(draft)},
        "supplier_evidence": supplier_rows[:20],
        "supplier_delivery_reliability": {"status": "not_measurable",
            "reason": "Haqiqiy va va’da qilingan yetkazib berish sanalari tarixi bo‘lmasa, kechikish foizi hisoblanmaydi."},
        "logistics": {"shipment_count": len(valid_shipments), "status_counts": dict(shipment_status)},
        "risks": risks, "data_gaps": sorted(gaps),
        "rules": ["Aniq xarid miqdorini faqat talab prognozi, yetkazish muddati, xavfsizlik zaxirasi va ochiq buyurtmalar yetarli bo‘lsa tavsiya qil.",
                  "Yetkazib beruvchi ishonchliligini faqat reyting yoki lead time asosida qat’iy baholama; real kechikish tarixi kerak.",
                  "Mavjud bo‘lmagan KPI, sana, narx yoki miqdorni taxmin qilma.",
                  "Bu brief faqat tahlil uchun; hech qanday yozuvni o‘zgartirmaydi."]
    }

def classify_question_scope(question: str) -> str:
    """Route a business question to the smallest relevant evidence domain."""
    q = str(question or "").casefold().replace("’", "'").replace("ʻ", "'")
    groups = {
        "supplier": ("yetkazib beruvchi", "ta'minotchi", "supplier", "vendor", "kechik", "lead time", "yetkazish muddati", "ishonchlilik"),
        "procurement": ("buyurtma", "xarid", "sotib ol", "purchase", "procurement", "qayta buyurtma", "reorder"),
        "forecast": ("prognoz", "talab", "demand", "forecast", "mavsum", "seasonal", "trend", "aniqlik"),
        "finance": ("pul", "kapital", "tannarx", "qiymat", "dead stock", "slow-moving", "turnover", "holding cost", "aylanma"),
        "logistics": ("transport", "yuk", "mashina", "shipment", "jo'nat", "logistika", "yetkazib berish holati"),
        "inventory": ("ombor", "qoldiq", "zaxira", "tugay", "mahsulot", "inventory", "stock", "ortiqcha"),
    }
    matched = [scope for scope, terms in groups.items() if any(term in q for term in terms)]
    # Explicit finance language should win over the generic word "ombor".
    # This keeps questions about money tied up in stock in the finance packet.
    strong_finance_terms = ("pul", "kapital", "tannarx", "dead stock", "slow-moving", "turnover", "holding cost", "aylanma")
    if "finance" in matched and any(term in q for term in strong_finance_terms) and set(matched).issubset({"finance", "inventory"}):
        return "finance"
    # Cross-functional prompts (including the built-in Advice and Analysis actions)
    # need a compact company-wide evidence packet, not one arbitrarily chosen domain.
    if len(matched) >= 2 or any(term in q for term in (
        "eng muhim 3 ta amaliy", "umumiy tahlil", "kuchli tomonlar",
        "korxonaning ombor", "korxona ma'lumotlariga qarab",
    )):
        return "overview"
    return matched[0] if matched else "general"


def select_question_context(snapshot: dict, question: str) -> dict:
    """Build a question-scoped evidence packet; never mutates or fabricates source data."""
    data = snapshot if isinstance(snapshot, dict) else {}
    scope = classify_question_scope(question)
    if scope == "general":
        result = dict(data)
    elif scope == "overview":
        # Keep cross-functional Advice/Analysis prompts small and evidence-rich.
        result = {key: data[key] for key in (
            "data_counts", "inventory_summary", "kpi_availability",
            "overstock_estimate", "context_note",
        ) if key in data}
        brief = data.get("analyst_brief")
        if isinstance(brief, dict):
            compact_brief = {}
            for key in ("inventory", "procurement", "supplier_evidence",
                        "supplier_delivery_reliability", "logistics", "risks", "data_gaps", "rules"):
                value = brief.get(key)
                if isinstance(value, list):
                    compact_brief[key] = value[:8]
                elif value is not None:
                    compact_brief[key] = value
            result["analyst_brief"] = compact_brief
        plan = data.get("smart_procurement_plan")
        if isinstance(plan, dict):
            compact_plan = {}
            for key, value in plan.items():
                if key in {"items", "products", "recommendations", "blocked_items"} and isinstance(value, list):
                    compact_plan[key] = value[:8]
                elif isinstance(value, (str, int, float, bool, type(None))):
                    compact_plan[key] = value
            result["smart_procurement_plan"] = compact_plan
        metrics = data.get("computed_metrics")
        if isinstance(metrics, list):
            result["computed_metrics"] = metrics[:8]
        reports = data.get("computed_reports")
        if isinstance(reports, dict):
            # Reports are preformatted, potentially long text; do not duplicate them
            # in a company-wide overview when the deterministic brief is available.
            result["available_report_sections"] = sorted(reports.keys())
    else:
        common = ("data_counts", "rules")
        fields = {
            "overview": (),
            "inventory": ("products", "inventory_summary", "computed_metrics", "risk_assessment"),
            "procurement": ("products", "suppliers", "orders", "demand_history", "smart_procurement_plan", "computed_metrics"),
            "forecast": ("products", "demand_history", "computed_metrics"),
            "finance": ("products", "inventory_summary", "overstock_estimate", "kpi_availability"),
            "supplier": ("suppliers", "orders", "shipments"),
            "logistics": ("vehicles", "shipments", "orders", "suppliers"),
        }[scope]
        result = {key: data[key] for key in (*common, *fields) if key in data}
        brief = data.get("analyst_brief")
        if isinstance(brief, dict) and scope != "overview":
            if scope == "overview":
                keys = ("inventory", "procurement", "supplier_evidence",
                        "supplier_delivery_reliability", "logistics", "risks", "data_gaps", "rules")
            elif scope == "inventory":
                keys = ("inventory", "risks", "data_gaps")
            elif scope == "procurement":
                keys = ("procurement", "risks", "data_gaps")
            elif scope == "supplier":
                keys = ("supplier_evidence", "supplier_delivery_reliability", "data_gaps")
            elif scope == "logistics":
                keys = ("logistics", "data_gaps")
            elif scope == "finance":
                keys = ("inventory", "data_gaps")
            else:
                keys = ("data_gaps",)
            result["analyst_brief"] = {key: brief[key] for key in keys if key in brief}
        reports = data.get("computed_reports")
        if scope == "forecast" and isinstance(reports, dict) and "forecast" in reports:
            result["computed_reports"] = {"forecast": reports["forecast"]}
    result["analysis_scope"] = {
        "domain": scope,
        "question": str(question or "")[:1000],
        "instruction": "Faqat shu savolga tegishli dalillardan foydalan. Yetishmayotgan maydonni ochiq ayt; boshqa bo‘limdan taxmin bilan xulosa chiqarmagin."
    }
    return result
