"""One-time patch: faster, more consistent bot menu buttons (same menu for owner and company members)
and a Mini App navigation bar that wraps instead of scrolling sideways."""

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


OLD_HOME = '''def _home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [_btn("⚡ Bugungi holat", "today")],
        [_btn("🤖 AI yordamchi", "ai")],
        [_btn("📱 To‘liq tizim", "full_menu")],
    ])
'''

NEW_HOME = '''def _home_keyboard() -> InlineKeyboardMarkup:
    """One-level home: the most used actions are a single tap away (same for owner and company members)."""
    rows = [
        [_btn("⚡ Bugungi holat", "today")],
        [_btn("📥 Kirim", "in"), _btn("📤 Chiqim", "out")],
        [_btn("📦 Ombor", "inventory"), _btn("➕ Mahsulot", "add")],
        [_btn("🛒 Xarid", "buy"), _btn("🚛 Transport", "transport")],
        [_btn("📊 Hisobotlar", "reports"), _btn("🧪 Simulyatsiya", "sim")],
        [_btn("🤖 AI yordamchi", "ai"), _btn("📥 Excel", "excel_upload")],
    ]
    base_url = (os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if base_url.startswith("https://"):
        from telegram import WebAppInfo
        rows.append([InlineKeyboardButton("📱 Mini App", web_app=WebAppInfo(url=base_url + "/supply-chain"))])
    return InlineKeyboardMarkup(rows)
'''

OLD_FULL_HEAD = '''def _full_home_keyboard() -> InlineKeyboardMarkup:
    rows = [
'''
NEW_FULL_HEAD = '''def _full_home_keyboard() -> InlineKeyboardMarkup:
    return _home_keyboard()


def _legacy_full_home_keyboard() -> InlineKeyboardMarkup:
    rows = [
'''

OLD_AI = '''def _ai_quick_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [_btn("🔴 Bugun nima tugayapti?", "aiq_stock")],
        [_btn("🛒 Nimalarga buyurtma beray?", "aiq_order")],
        [_btn("💰 Qayerda pulim ko‘p yotibdi?", "aiq_money")],
        [_btn("🚚 Qaysi yetkazib beruvchi xavfli?", "aiq_supplier")],
        [_btn("✍️ O‘zim savol beraman", "ai_custom")],
        [_btn("🛒 Tavsiya etilgan xarid", "ai_cart")],
        [_btn("📊 Ombor hisobotini rasmda ko‘rish", "ai_report")],
        [_btn("⬅️ Menyu", "home")],
    ])
'''

NEW_AI = '''def _ai_quick_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [_btn("🔴 Nima tugayapti?", "aiq_stock"), _btn("🛒 Nimani buyurtma?", "aiq_order")],
        [_btn("💰 Yotgan pul", "aiq_money"), _btn("🚚 Xavfli ta’minot", "aiq_supplier")],
        [_btn("✍️ O‘zim savol beraman", "ai_custom")],
        [_btn("🛒 Tavsiya etilgan xarid", "ai_cart"), _btn("📊 Rasmli hisobot", "ai_report")],
        [_btn("⬅️ Menyu", "home")],
    ])
'''


def patch_supply_chain(s):
    if "_legacy_full_home_keyboard" in s:
        return s
    s = rep(s, OLD_HOME, NEW_HOME)
    s = rep(s, OLD_FULL_HEAD, NEW_FULL_HEAD)
    s = rep(s, OLD_AI, NEW_AI)
    s = rep(s, 'InlineKeyboardButton("⬅️ Supply Chain", callback_data="sc:buy")',
            'InlineKeyboardButton("⬅️ Xarid", callback_data="sc:buy")')
    s = rep(s, 'InlineKeyboardButton("⬅️ Supply Chain", callback_data="sc:transport")',
            'InlineKeyboardButton("⬅️ Transport", callback_data="sc:transport")')
    return s


NAV_CSS = '''    .nav{flex-wrap:wrap;overflow:visible}
    .nav button{flex:1 1 auto;padding:9px 12px}
'''


def patch_html(s):
    if ".nav{flex-wrap:wrap" in s:
        return s
    return rep(s, "    #print-area{display:none}\n", NAV_CSS + "    #print-area{display:none}\n")


patch_file("supply_chain.py", patch_supply_chain)
patch_file("supply_chain_mini_app.html", patch_html)
print("\n".join(status))
