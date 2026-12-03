"""Check server-side report generation with realistic, minimal and tenant-like snapshots (analysis helper)."""
import copy
import io
import os
import sys
import traceback
import zipfile

sys.path.insert(0, os.getcwd())
LINES = []


def log(*parts):
    LINES.append(" ".join(str(p) for p in parts))


try:
    import supply_chain as sc
except Exception:  # noqa: BLE001
    log("IMPORT FAILED:", traceback.format_exc()[-600:])
    sc = None


def full_snapshot():
    products = {}
    for i in range(1, 13):
        sku = f"P-{i:03d}"
        products[sku] = {"sku": sku, "name": f"Mahsulot {i}", "unit": "kg", "quantity": 40 * i, "reorder_point": 120,
                         "unit_cost": 10000 + i * 500, "annual_demand": 1200 + i * 100, "lead_time_days": 5}
    snap = sc._empty()
    snap["products"] = products
    snap["suppliers"] = {"S-1": {"name": "Ta'minotchi", "lead_time_days": 5, "rating": 4}}
    snap["orders"] = [{"id": "PO-1", "sku": "P-001", "supplier_id": "S-1", "quantity": 100, "status": "draft"}]
    snap["vehicles"] = [{"id": "V-1", "name": "Isuzu", "capacity": 3000, "cost_per_km": 4000}]
    snap["shipments"] = [{"id": "SH-1", "sku": "P-001", "quantity": 50, "destination": "Toshkent", "status": "planned"}]
    return snap


CASES = {
    "full(normalized)": full_snapshot,
    "empty(normalized)": lambda: sc._empty(),
    "tenant-like (only products, missing keys)": lambda: {"version": 2, "products": full_snapshot()["products"]},
    "tenant-like (keys present but null)": lambda: {"version": 2, "products": full_snapshot()["products"], "orders": None, "suppliers": None, "movements": None},
}

if sc is not None:
    for label, make in CASES.items():
        snap = make()
        log(f"\n--- snapshot: {label}")
        for kind, only in (("inventory", ["Mahsulotlar"]), ("orders", ["Buyurtmalar"]), ("shipments", ["Transport"]), ("all", None)):
            for fmt in ("xlsx", "pdf", "csv"):
                try:
                    data = copy.deepcopy(snap)
                    if fmt == "xlsx":
                        payload = sc._xlsx_bytes(data, only)
                        ok = payload[:2] == b"PK" and zipfile.is_zipfile(io.BytesIO(payload))
                    elif fmt == "pdf":
                        payload = sc._pdf_bytes(data, only)
                        ok = payload[:4] == b"%PDF"
                    else:
                        tables = sc._report_tables(data)
                        payload = repr(list(tables)).encode()
                        ok = bool(tables)
                    log(f"{kind:9s} {fmt:5s} ->", "OK" if ok else "BAD OUTPUT", len(payload), "bytes")
                except Exception as exc:  # noqa: BLE001
                    log(f"{kind:9s} {fmt:5s} -> FAILED:", type(exc).__name__, str(exc)[:140])
    # does the normalizer repair the tenant-like snapshots?
    if hasattr(sc, "_normalize_snapshot"):
        snap = sc._normalize_snapshot({"version": 2, "products": full_snapshot()["products"], "orders": None})
        try:
            sc._xlsx_bytes(snap, None)
            sc._pdf_bytes(copy.deepcopy(snap), None)
            log("\nnormalized tenant-like snapshot -> xlsx+pdf OK")
        except Exception as exc:  # noqa: BLE001
            log("\nnormalized tenant-like snapshot -> FAILED:", type(exc).__name__, str(exc)[:140])

os.makedirs("analysis", exist_ok=True)
open("analysis/report_probe.txt", "w", encoding="utf-8").write("\n".join(LINES))
print("\n".join(LINES))
