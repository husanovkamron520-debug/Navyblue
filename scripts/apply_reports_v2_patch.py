"""One-time patch: every Excel/PDF report (Mini App, bot menu, chat delivery) uses the readable builders.

The old writers stay as a fallback: if the new builder fails for any reason the old report is produced.
"""

status = []


def rep(s, old, new):
    found = s.count(old)
    if found != 1:
        raise SystemExit(f"anchor matched {found} times (expected 1): {old[:70]!r}")
    return s.replace(old, new)


ANCHOR = '    return await _company_dispatch(_open_ai_impl, update, context, "command")\n'

WRAPPERS = ANCHOR + '''

_orig_xlsx_bytes = _xlsx_bytes
_orig_pdf_bytes = _pdf_bytes


def _xlsx_bytes(data: dict[str, Any], only: Any = None) -> bytes:
    """Formatted Excel report (falls back to the old writer on any error)."""
    try:
        import supply_chain_reports as _reports
        tables = _report_tables(data)
        if only:
            tables = {name: rows for name, rows in tables.items() if name in only}
        return _reports.build_xlsx(tables)
    except Exception:
        import logging as _logging
        _logging.getLogger(__name__).exception("New Excel report failed; using the old writer")
        return _orig_xlsx_bytes(data, only)


def _pdf_bytes(data: dict[str, Any], only: Any = None) -> bytes:
    """Compact PDF summary (falls back to the old writer on any error)."""
    try:
        import supply_chain_reports as _reports
        kind = "all"
        if only and len(only) == 1:
            kind = {"Mahsulotlar": "inventory", "Buyurtmalar": "orders", "Transport": "shipments"}.get(only[0], "all")
        return _reports.build_pdf(_report_tables(data), kind)
    except Exception:
        import logging as _logging
        _logging.getLogger(__name__).exception("New PDF report failed; using the old writer")
        return _orig_pdf_bytes(data, only)
'''


def patch_supply_chain(s):
    if "_orig_xlsx_bytes" in s:
        return s
    return rep(s, ANCHOR, WRAPPERS)


try:
    path = "supply_chain.py"
    s = open(path, encoding="utf-8").read()
    new = patch_supply_chain(s)
    if new == s:
        status.append(f"{path}: already applied")
    else:
        open(path, "w", encoding="utf-8").write(new)
        status.append(f"{path}: OK")
except SystemExit as exc:
    status.append(f"supply_chain.py: FAILED - {exc}")
print("\n".join(status))
