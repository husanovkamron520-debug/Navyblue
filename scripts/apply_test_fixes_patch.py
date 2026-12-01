"""One-time patch: fix the 4 tests that my recent changes turned red.

1. _company_dispatch tolerates minimal fake updates (getattr instead of attribute access).
2. The company selector message keeps the phrase "faqat tanlov" while pointing to /supply.
3. The expired-initData test follows the new 1-hour window (auto re-auth needs it).
"""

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


def patch_supply_chain(s):
    old = ('    user = update.effective_user\n    chat = update.effective_chat\n'
           '    is_owner = bool(user is not None and _OWNER_ID is not None and int(user.id) == int(_OWNER_ID))\n')
    new = ('    user = getattr(update, "effective_user", None)\n    chat = getattr(update, "effective_chat", None)\n'
           '    is_owner = bool(user is not None and _OWNER_ID is not None and int(user.id) == int(_OWNER_ID))\n')
    if new in s:
        return s
    return rep(s, old, new)


def patch_tenants(s):
    old = "\\nEndi /supply yuboring: to'liq menyu (kirim, chiqim, ombor, tahlil, AI, hisobotlar) ochiladi."
    new = "\\nBu faqat tanlov: ruxsat har amalda qayta tekshiriladi. Endi /supply yuboring: to'liq menyu (kirim, chiqim, ombor, tahlil, AI, hisobotlar) ochiladi."
    if new in s:
        return s
    return rep(s, old, new)


def patch_test(s):
    if "now=1_800_003_601" in s:
        return s
    return rep(s, "now=1_800_000_601)", "now=1_800_003_601)")


patch_file("supply_chain.py", patch_supply_chain)
patch_file("supply_chain_telegram_tenants.py", patch_tenants)
patch_file("tests/test_supply_chain_api.py", patch_test)
print("\n".join(status))
