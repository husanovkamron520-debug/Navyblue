"""Print the import branch of the POST handler (analysis helper, read-only)."""
import os
import re

lines = open("bot.py", encoding="utf-8").read().split("\n")
out = []
start = next((i for i, l in enumerate(lines) if "is_import = parsed.path" in l), None)
if start is not None:
    out.append(f"===== bot.py lines {start + 1}-{start + 170} =====\n" + "\n".join(f"{i + 1}: {lines[i][:190]}" for i in range(start, min(len(lines), start + 170))))
for path in ("supply_chain_mini_app_import.py", "supply_chain_import.py"):
    if os.path.exists(path):
        src = open(path, encoding="utf-8").read().split("\n")
        hits = [f"{path}:{i + 1}: {l.strip()[:170]}" for i, l in enumerate(src) if re.search(r"permission|def |raise |MAX_|limit", l)]
        out.append(f"===== {path} (outline) =====\n" + "\n".join(hits[:70]))
os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written")
