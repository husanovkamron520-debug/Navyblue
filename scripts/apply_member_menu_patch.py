"""One-time patch: company members get the full menu automatically.

* The active company is auto-detected from the live membership list (survives bot restarts).
* /start shows the same full menu to company members (non-members keep the invite-code welcome).
* New /ai command opens the AI advisor for owner and members.
* Excel upload by a member with several companies shows the company selector instead of staying silent.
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


OLD_RESOLVE = '''    quiet = None if kind != "text" else False
    company_id = context.user_data.get(_sc_tt._ACTIVE_COMPANY_KEY) if isinstance(context.user_data, dict) else None
    factory = _TENANT_STORE_FACTORY
    if factory is None or not company_id:
        if kind == "command" and update.effective_message is not None:
            await update.effective_message.reply_text("Avval /sc orqali korxonangizni tanlang, so'ng /supply ni qayta yuboring.")
        elif kind == "callback" and update.callback_query is not None:
            await update.callback_query.answer("Avval /sc orqali korxonani tanlang.", show_alert=True)
        return quiet
    store = factory()
'''

NEW_RESOLVE = '''    quiet = None if kind != "text" else False
    factory = _TENANT_STORE_FACTORY
    user_data = context.user_data if isinstance(context.user_data, dict) else None
    if factory is None or user_data is None:
        return quiet
    company_id = user_data.get(_sc_tt._ACTIVE_COMPANY_KEY)
    if not company_id:
        now_ts = datetime.now().timestamp()
        if kind in ("text", "document") and now_ts < float(user_data.get("_sc_no_company_until", 0) or 0):
            return quiet
        try:
            companies = await asyncio.to_thread(_member_company_ids, factory(), int(user.id))
        except Exception:
            return quiet
        if len(companies) == 1:
            company_id = companies[0]
            user_data[_sc_tt._ACTIVE_COMPANY_KEY] = company_id
        elif not companies:
            user_data["_sc_no_company_until"] = now_ts + 600
            if kind == "command" and update.effective_message is not None:
                await update.effective_message.reply_text("Siz hali hech qaysi korxonaga a'zo emassiz. Egasidan taklif kodini oling va Mini App'da kiriting.")
            elif kind == "callback" and update.callback_query is not None:
                await update.callback_query.answer("Siz hali hech qaysi korxonaga a'zo emassiz.", show_alert=True)
            return quiet
        else:
            if kind in ("command", "callback", "document"):
                await _sc_tt.telegram_company_list(update, context, factory)
            return quiet
    store = factory()
'''

TAIL_ANCHOR = '''async def _serialized_excel_document(update, context):
    return await _company_dispatch(_orig_serialized_excel_document, update, context, "document")
'''

TAIL_NEW = TAIL_ANCHOR + '''

def _member_company_ids(store, user_id):
    """Active company ids of a Telegram user (live database lookup)."""
    import supply_chain_telegram_tenants as _sc_tt
    ids = []
    for row in store.list_companies(user_id) or []:
        if not isinstance(row, dict) or row.get("status", "active") != "active":
            continue
        company = row.get("sc_companies")
        if isinstance(company, list):
            company = company[0] if company else None
        company_id = (company.get("id") if isinstance(company, dict) else None) or row.get("company_id")
        if isinstance(company_id, str) and _sc_tt._COMPANY_ID.fullmatch(company_id) and company_id.lower() not in ids:
            ids.append(company_id.lower())
    return ids


async def open_supply_if_member(update, context) -> bool:
    """/start for company members: show the same full menu the owner sees. False for non-members."""
    import supply_chain_telegram_tenants as _sc_tt
    user = update.effective_user
    chat = update.effective_chat
    factory = _TENANT_STORE_FACTORY
    if (user is None or chat is None or chat.type != ChatType.PRIVATE or factory is None
            or not isinstance(context.user_data, dict)):
        return False
    try:
        companies = await asyncio.to_thread(_member_company_ids, factory(), int(user.id))
    except Exception:
        return False
    if not companies:
        return False
    if len(companies) == 1:
        context.user_data[_sc_tt._ACTIVE_COMPANY_KEY] = companies[0]
        await open_supply(update, context)
        return True
    await _sc_tt.telegram_company_list(update, context, factory)
    return True


async def _open_ai_impl(update, context):
    if not _allowed(update):
        return
    _ai_keep_mode(context)
    context.user_data.pop("_sc_ai_draft_candidates", None)
    await _reply(update.effective_message, "🤖 AI MASLAHATCHI\\n\\nQaysi masalada yordam kerak? Tugmani tanlang yoki savolingizni shunchaki yozing.", _ai_quick_keyboard())


async def open_ai_command(update, context):
    """/ai: AI advisor for the owner (own data) and company members (their company)."""
    return await _company_dispatch(_open_ai_impl, update, context, "command")
'''


def patch_supply_chain(s):
    if "open_supply_if_member" in s:
        return s
    s = rep(s, OLD_RESOLVE, NEW_RESOLVE)
    s = rep(s, TAIL_ANCHOR, TAIL_NEW)
    return s


def patch_bot(s):
    if "open_supply_if_member" in s:
        return s
    s = rep(s, "    if is_bot_owner(chat_id):\n        await supply_chain.open_supply(update, context)\n        return\n",
            "    if is_bot_owner(chat_id):\n        await supply_chain.open_supply(update, context)\n        return\n"
            "    if await supply_chain.open_supply_if_member(update, context):\n        return\n")
    pattern = re.compile(r'^(\s*)app\.add_handler\(CommandHandler\("start", start_command\)\)[ \t]*$', re.M)
    if len(pattern.findall(s)) != 1:
        raise SystemExit("start handler registration not found exactly once")
    s = pattern.sub(lambda m: m.group(0) + "\n" + m.group(1) + 'app.add_handler(CommandHandler("ai", supply_chain.open_ai_command, filters=filters.ChatType.PRIVATE))', s, count=1)
    return s


def patch_tenants(s):
    old = "\\nBu faqat tanlov. Ombor uchun /sc_ombor, mahsulot uchun /sc_qosh, xarid va transport buyruqlaridan foydalaning."
    new = "\\nEndi /supply yuboring: to'liq menyu (kirim, chiqim, ombor, tahlil, AI, hisobotlar) ochiladi."
    if new in s:
        return s
    return rep(s, old, new)


patch_file("supply_chain.py", patch_supply_chain)
patch_file("bot.py", patch_bot)
patch_file("supply_chain_telegram_tenants.py", patch_tenants)
print("\n".join(status))
