"""One-time patch: the Mini App waits up to 45 s (instead of 15 s) for a sleeping/cold server.
The "outcome unknown" detector accepts both the old and the new message."""

status = []


def rep(s, old, new):
    found = s.count(old)
    if found != 1:
        raise SystemExit(f"anchor matched {found} times (expected 1): {old[:70]!r}")
    return s.replace(old, new)


def patch_html(s):
    if "(15|45) soniya ichida javob bermadi" in s:
        return s
    s = rep(s, 'path==="/sc-api/v1/tenant/ai" ? 50000 : 15000', 'path==="/sc-api/v1/tenant/ai" ? 50000 : 45000')
    s = rep(s, '"Server 15 soniya ichida javob bermadi.', '"Server 45 soniya ichida javob bermadi.')
    s = rep(s, "controller.abort(),15000)", "controller.abort(),45000)")
    s = rep(s, '"Telegram sessiyasi 15 soniyada ochilmadi."', '"Telegram sessiyasi 45 soniyada ochilmadi."')
    s = rep(s, "|15 soniya ichida javob bermadi|", "|(15|45) soniya ichida javob bermadi|")
    return s


try:
    path = "supply_chain_mini_app.html"
    s = open(path, encoding="utf-8").read()
    new = patch_html(s)
    if new == s:
        status.append(f"{path}: already applied")
    else:
        open(path, "w", encoding="utf-8").write(new)
        status.append(f"{path}: OK")
except SystemExit as exc:
    status.append(f"supply_chain_mini_app.html: FAILED - {exc}")
print("\n".join(status))
