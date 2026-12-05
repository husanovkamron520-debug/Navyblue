"""Find the permission used by the Excel import and role-aware tab logic (analysis helper, read-only)."""
import os
import re

out = []


def grep(path, pattern, before=1, after=3, limit=40):
    lines = open(path, encoding="utf-8").read().split("\n")
    chunks = []
    for i, line in enumerate(lines):
        if re.search(pattern, line):
            lo, hi = max(0, i - before), min(len(lines), i + after + 1)
            chunks.append(f"--- {path}:{i + 1}\n" + "\n".join(l[:200] for l in lines[lo:hi]))
    out.append(f"===== {path} /{pattern}/ ({len(chunks)} hits) =====\n" + "\n".join(chunks[:limit]))


grep("bot.py", r"inventory/import|\"inventory\.import\"|inventory\.import|def _sc_import|import_inventory", 2, 6, 14)
grep("supply_chain_tenants.py", r"import", 1, 2, 12)
grep("supply_chain_mini_app.html", r"tenantRole|canImport|data-view=\"excel\"|nav button|function applyRole", 0, 1, 30)

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written")
