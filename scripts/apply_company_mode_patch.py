"""One-time patch: make the owner's Supply Chain bot menu usable by company members.

Company members (non-owner) who selected a company with /sc get the full /supply menu, free-text input,
Excel upload, AI advisor and reports working on THEIR company snapshot. Writes are role-checked per changed
section and committed with the same CAS/idempotency machinery as the Mini App. The owner's own (legacy)
dataset and behaviour are untouched.
"""
import re

status = []


def rep(s, old, new):
    found = s.count(old)
    if found != 1:
        raise SystemExit(f"anchor matched {found} times (expected 1): {old[:70]!r}")
    return s.replace(old, new)


def patch_file(path, fn):
    try:
        s = open(path, encoding="utf-8").read()
        new = fn(s)
        if new == s:
            status.append(f"{path}: already applied")
            return
        open(path, "w", encoding="utf-8").write(new)
        status.append(f"{path}: OK")
    except SystemExit as exc:
        status.append(f"{path}: FAILED - {exc}")
    except Exception as exc:  # noqa: BLE001
        status.append(f"{path}: FAILED - {exc!r}")


PART_A = r'''_TENANT_CTX = contextvars.ContextVar("supply_chain_tenant_context", default=None)
_TENANT_STORE_FACTORY: Callable[[], Any] | None = None
_TENANT_KEY_PERMISSIONS = {
    "products": "inventory.write", "movements": "inventory.write", "demand_history": "inventory.write",
    "scenarios": "inventory.write", "alert_state": "inventory.write",
    "suppliers": "procurement.write", "orders": "procurement.write",
    "vehicles": "logistics.write", "shipments": "logistics.write",
}


def set_tenant_store_factory(factory: Callable[[], Any]) -> None:
    """bot.py injects a factory returning a server-side TenantStore."""
    global _TENANT_STORE_FACTORY
    _TENANT_STORE_FACTORY = factory


def _normalize_snapshot(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = _empty()
    for key, default in _empty().items():
        if key not in raw or not isinstance(raw[key], type(default)):
            raw[key] = default
    return raw


async def _save_company(data: dict[str, Any]) -> None:
    """Persist a company-mode mutation: role-checked per changed section, CAS-protected."""
    import copy as _copy
    import hashlib as _hashlib
    import supply_chain_tenants as _sc_tn
    ctx = _TENANT_CTX.get()
    changed = [key for key in data
               if key not in ("version", "_operation_receipts") and data.get(key) != ctx["original"].get(key)]
    if not changed:
        return
    needed = sorted({_TENANT_KEY_PERMISSIONS.get(key, "company.admin") for key in changed})
    operation = _SC_OPERATION_CONTEXT.get()
    ctx["seq"] += 1
    kwargs: dict[str, Any] = {}
    if operation:
        suffix = "" if ctx["seq"] == 1 else "-" + str(ctx["seq"])
        kwargs = {
            "operation_id": (operation[0] + suffix)[:128],
            "request_hash": operation[1] if ctx["seq"] == 1 else _hashlib.sha256((operation[1] + suffix).encode("utf-8")).hexdigest(),
        }
    store = ctx["store"]
    company_id, user_id, version = ctx["company_id"], ctx["user_id"], ctx["version"]
    payload = {key: _copy.deepcopy(data[key]) for key in changed}

    def persist() -> dict[str, Any]:
        for permission in needed:
            store.require_permission(company_id, user_id, permission)

        def mutator(candidate: dict[str, Any]) -> dict[str, Any]:
            for key, value in payload.items():
                candidate[key] = value
            return {"changed": changed}

        return store.mutate_snapshot(company_id, user_id, needed[0], mutator, expected_version=version, **kwargs)

    try:
        mutation = await asyncio.to_thread(persist)
    except _sc_tn.SnapshotVersionConflict as exc:
        raise sc_persistence.VersionConflict("Korxona ma'lumotlari boshqa joyda o'zgargan. Menyuni qayta oching va urinib ko'ring.") from exc
    except _sc_tn.PermissionDenied as exc:
        raise sc_persistence.PersistenceError("Bu amal uchun sizning rolingizda ruxsat yo'q.") from exc
    except _sc_tn.MembershipRequired as exc:
        raise sc_persistence.PersistenceError("Siz bu korxonada faol a'zo emassiz.") from exc
    except _sc_tn.TenantError as exc:
        raise sc_persistence.PersistenceError(str(exc) or "Korxona ma'lumotlarini saqlab bo'lmadi.") from exc
    ctx["version"] = mutation["version"]
    ctx["original"] = _copy.deepcopy(_normalize_snapshot(_copy.deepcopy(mutation["snapshot"])))
    data["version"] = mutation["version"]


async def _company_dispatch(handler, update, context, kind: str):
    """Run an owner-menu handler against the caller's selected company (non-owner members only)."""
    import copy as _copy
    import supply_chain_telegram_tenants as _sc_tt
    user = update.effective_user
    chat = update.effective_chat
    is_owner = bool(user is not None and _OWNER_ID is not None and int(user.id) == int(_OWNER_ID))
    if is_owner or user is None or chat is None or chat.type != ChatType.PRIVATE:
        return await handler(update, context)
    quiet = None if kind != "text" else False
    company_id = context.user_data.get(_sc_tt._ACTIVE_COMPANY_KEY) if isinstance(context.user_data, dict) else None
    factory = _TENANT_STORE_FACTORY
    if factory is None or not company_id:
        if kind == "command" and update.effective_message is not None:
            await update.effective_message.reply_text("Avval /sc orqali korxonangizni tanlang, so'ng /supply ni qayta yuboring.")
        elif kind == "callback" and update.callback_query is not None:
            await update.callback_query.answer("Avval /sc orqali korxonani tanlang.", show_alert=True)
        return quiet
    store = factory()
    try:
        tctx = await asyncio.to_thread(
            _sc_tt.resolve_telegram_tenant_context, update, context.user_data, store, ("inventory.read",))
    except _sc_tt.TelegramTenantContextError as exc:
        if kind == "command" and update.effective_message is not None:
            await update.effective_message.reply_text(str(exc))
        elif kind == "callback" and update.callback_query is not None:
            await update.callback_query.answer(str(exc), show_alert=True)
        return quiet
    snapshot = _normalize_snapshot(_copy.deepcopy(tctx.snapshot))
    token = _TENANT_CTX.set({
        "store": store, "company_id": tctx.company_id, "user_id": tctx.telegram_user_id, "role": tctx.role,
        "version": tctx.version, "snapshot": snapshot, "original": _copy.deepcopy(snapshot), "seq": 0,
    })
    try:
        return await handler(update, context)
    finally:
        _TENANT_CTX.reset(token)


'''

PART_B = r'''_orig_open_supply = open_supply
_orig_serialized_callback = _serialized_callback
_orig_serialized_text = _serialized_text
_orig_serialized_excel_document = _serialized_excel_document


async def open_supply(update, context):
    return await _company_dispatch(_orig_open_supply, update, context, "command")


async def _serialized_callback(update, context):
    return await _company_dispatch(_orig_serialized_callback, update, context, "callback")


async def _serialized_text(update, context):
    return await _company_dispatch(_orig_serialized_text, update, context, "text")


async def _serialized_excel_document(update, context):
    return await _company_dispatch(_orig_serialized_excel_document, update, context, "document")
'''


def patch_supply_chain(s):
    if "_TENANT_CTX" in s:
        return s
    s = rep(s, "\ndef _now() -> str:\n", "\n" + PART_A + "\ndef _now() -> str:\n")
    s = rep(s, "def _data() -> dict[str, Any]:\n    if _LOAD is None:\n        return _empty()\n",
            "def _data() -> dict[str, Any]:\n    tenant = _TENANT_CTX.get()\n    if tenant is not None:\n        return tenant[\"snapshot\"]\n    if _LOAD is None:\n        return _empty()\n")
    s = rep(s, "async def _save(data: dict[str, Any]) -> None:\n    if _SAVE is None:\n        return\n",
            "async def _save(data: dict[str, Any]) -> None:\n    if _TENANT_CTX.get() is not None:\n        await _save_company(data)\n        return\n    if _SAVE is None:\n        return\n")
    s = rep(s, "def _allowed(update: Update) -> bool:\n    chat = update.effective_chat\n",
            "def _allowed(update: Update) -> bool:\n    if _TENANT_CTX.get() is not None:\n        return True\n    chat = update.effective_chat\n")
    s = rep(s, "def on_text_handler():\n    return _serialized_text\n",
            "def on_text_handler():\n    return _serialized_text\n\n\n" + PART_B)
    return s


def patch_bot(s):
    if "set_tenant_store_factory" in s:
        return s
    pattern = re.compile(
        r"^(\s*)supply_chain\.install\(app, load_json, save_json, OWNER_CHAT_ID, ai_client=ai_client, ai_model=AI_MODEL_NAME\)[ \t]*$",
        re.M)
    matches = pattern.findall(s)
    if len(matches) != 1:
        raise SystemExit(f"install call matched {len(matches)} times (expected 1)")
    return pattern.sub(lambda m: m.group(0) + "\n" + m.group(1) + "supply_chain.set_tenant_store_factory(lambda: sc_tenants.TenantStore(_db_request))", s, count=1)


patch_file("supply_chain.py", patch_supply_chain)
patch_file("bot.py", patch_bot)
print("\n".join(status))
