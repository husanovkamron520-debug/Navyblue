"""One-time patch: reports tolerate null sections; Mini App waits up to 45 s for a sleeping server."""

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


def patch_bot(s):
    if "snapshot = supply_chain._normalize_snapshot(copy.deepcopy(snapshot))" in s:
        return s
    return rep(s, "    only = _SC_REPORT_SHEETS[kind]\n    title = _SC_REPORT_TITLES[kind]\n",
               "    snapshot = supply_chain._normalize_snapshot(copy.deepcopy(snapshot))\n"
               "    only = _SC_REPORT_SHEETS[kind]\n    title = _SC_REPORT_TITLES[kind]\n")


def patch_html(s):
    if "controller.abort(), 45000" in s:
        return s
    if s.count("controller.abort(), 15000") < 1:
        raise SystemExit("15 second timeout not found")
    s = s.replace("controller.abort(), 15000", "controller.abort(), 45000")
    s = s.replace("15 soniya", "45 soniya")
    return s


patch_file("bot.py", patch_bot)
patch_file("supply_chain_mini_app.html", patch_html)
print("\n".join(status))
