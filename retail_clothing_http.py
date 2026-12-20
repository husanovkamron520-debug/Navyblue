"""Tenant-authenticated HTTP handlers for the Retail Clothing pilot."""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
import logging

import retail_clothing
import supply_chain_tenants as sc_tenants
import supply_chain_persistence as sc_persistence


GET_PATH = "/sc-api/v1/retail/catalog"
POST_PATHS = {
    "/sc-api/v1/retail/profile": "profile",
    "/sc-api/v1/retail/products": "product",
    "/sc-api/v1/retail/sales": "sale",
    "/sc-api/v1/retail/stock-in": "stock_in",
    "/sc-api/v1/retail/stocktake": "stocktake",
    "/sc-api/v1/retail/opening-inventory": "opening_inventory",
    "/sc-api/v1/retail/returns": "return",
}


def handle_get(handler, parsed, db_request, limiter=None):
    if parsed.path != GET_PATH:
        handler._sc_error("not_found", "Retail API endpoint topilmadi.", 404)
        return
    context = handler._sc_tenant_context("inventory.read")
    if context is None:
        handler._sc_error("unauthorized", "Retail Clothing uchun korxona sessiyasi talab qilinadi.", 401)
        return
    if context is False:
        return
    if limiter is not None and not limiter.allow(
            "read:retail:" + str(context["company_id"]) + ":" + str(context["user_id"])):
        handler._sc_error("rate_limited", "Retail so'rovlari limiti tugadi. Birozdan keyin urinib ko'ring.", 429)
        return
    try:
        store = sc_tenants.TenantStore(db_request)
        record = store.load_snapshot_record(context["company_id"])
        result = retail_clothing.list_catalog(record["data"])
        handler._sc_json({"data": result, "meta": {"request_id": uuid.uuid4().hex,
                                                   "data_version": record["version"]}, "error": None})
    except Exception:
        logging.exception("Retail catalog read failed")
        handler._sc_error("storage_error", "Retail katalogini yuklab bo'lmadi.", 503)


def handle_post(handler, parsed, db_request, db_enabled=True, limiter=None):
    action = POST_PATHS.get(parsed.path)
    if not action:
        handler._sc_error("not_found", "Retail API endpoint topilmadi.", 404)
        return
    context = handler._sc_tenant_context("inventory.write")
    if context is None:
        handler._sc_error("unauthorized", "Retail Clothing uchun korxona sessiyasi talab qilinadi.", 401)
        return
    if context is False:
        return
    # Profile activation changes the tenant's business mode; inventory-write
    # permission alone is not sufficient. Re-check the live role supplied by
    # _sc_tenant_context (which reads membership from the database).
    if action == "profile" and str(context.get("role") or "").strip().lower() not in {"owner", "admin"}:
        handler._sc_error("forbidden", "Retail profilini faqat korxona egasi yoki administratori yoqishi mumkin.", 403)
        return
    if limiter is not None and not limiter.allow(
            "write:retail:" + str(context["company_id"]) + ":" + str(context["user_id"])):
        handler._sc_error("rate_limited", "Retail yozuvlari limiti tugadi. Birozdan keyin urinib ko'ring.", 429)
        return
    if not db_enabled:
        handler._sc_error("storage_unavailable", "Retail pilot uchun Supabase saqlash xizmati kerak.", 503)
        return
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1_000_000:
            handler._sc_error("invalid_request", "So'rov hajmi noto'g'ri.", 413)
            return
        if "application/json" not in handler.headers.get("Content-Type", "").lower():
            handler._sc_error("invalid_request", "JSON format talab qilinadi.", 415)
            return
        raw = handler.rfile.read(length)
        if len(raw) != length:
            handler._sc_error("invalid_request", "So'rov to'liq kelmadi.", 400)
            return
        request = json.loads(raw.decode("utf-8"))
        if not isinstance(request, dict):
            raise ValueError("So'rov obyekti noto'g'ri.")
        expected = request.get("expected_version")
        operation_id = request.get("operation_id")
        payload = {key: value for key, value in request.items()
                   if key not in {"expected_version", "operation_id"}}
        if not payload:
            raise ValueError("Amal ma'lumoti kiritilmagan.")
        if not isinstance(operation_id, str) or not operation_id:
            raise ValueError("operation_id majburiy.")
        if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
            raise ValueError("expected_version noto'g'ri.")
        request_hash = hashlib.sha256(json.dumps(
            {"action": action, "payload": payload},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")).hexdigest()

        if action == "sale" and not payload.get("sale_id"):
            payload["sale_id"] = operation_id

        def mutate(snapshot):
            if action == "profile":
                return retail_clothing.set_retail_profile(
                    snapshot, payload.get("enabled") is True, str(context["user_id"]))
            if action == "product":
                return retail_clothing.apply_product_create(snapshot, payload, str(context["user_id"]))
            if action == "sale":
                return retail_clothing.apply_sale(snapshot, payload, str(context["user_id"]))
            if action == "stock_in":
                return retail_clothing.apply_stock_in(snapshot, payload, str(context["user_id"]))
            if action == "stocktake":
                return retail_clothing.apply_stocktake(snapshot, payload, str(context["user_id"]))
            if action == "opening_inventory":
                return retail_clothing.apply_opening_inventory(snapshot, payload, str(context["user_id"]))
            if action == "return":
                return retail_clothing.apply_return(snapshot, payload, str(context["user_id"]))
            raise ValueError("Retail amali topilmadi.")

        store = sc_tenants.TenantStore(db_request)
        committed = store.mutate_snapshot(
            context["company_id"], context["user_id"], "inventory.write", mutate,
            expected_version=expected, operation_id=operation_id, request_hash=request_hash,
        )
        public_result = copy.deepcopy(committed["result"])
        if isinstance(public_result, dict):
            public_result.pop("actor", None)
        handler._sc_json({
            "data": public_result,
            "meta": {"request_id": uuid.uuid4().hex, "data_version": committed["version"]},
            "error": None,
        }, 200 if committed.get("replayed") else 201)
    except sc_tenants.TenantOperationConflict as exc:
        handler._sc_error("idempotency_conflict", str(exc), 409)
    except sc_tenants.SnapshotVersionConflict:
        handler._sc_error("version_conflict", "Ma'lumotlar o'zgargan. Sahifani yangilang.", 409)
    except sc_tenants.MembershipRequired as exc:
        handler._sc_error("forbidden", str(exc), 403)
    except sc_tenants.PermissionDenied as exc:
        handler._sc_error("forbidden", str(exc), 403)
    except sc_tenants.TenantError as exc:
        handler._sc_error("tenant_error", str(exc), 400)
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        handler._sc_error("invalid_request", str(exc) or "So'rov noto'g'ri.", 400)
    except sc_persistence.CommitOutcomeUnknown:
        handler._sc_error("outcome_unknown", "Saqlash natijasi tasdiqlanmadi. Qayta yuborishdan oldin katalogni yangilang.", 503)
    except sc_persistence.PersistenceError as exc:
        handler._sc_error("storage_error", str(exc), 503)
    except Exception:
        logging.exception("Retail mutation failed")
        handler._sc_error("internal_error", "Retail amalini bajarib bo'lmadi.", 500)
