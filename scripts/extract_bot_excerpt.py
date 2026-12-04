"""Find timeout lines in the Mini App (analysis helper, read-only)."""
import os
import re

lines = open("supply_chain_mini_app.html", encoding="utf-8").read().split("\n")
hits = [f"{i + 1}: {l.strip()[:200]}" for i, l in enumerate(lines) if re.search(r"15000|15 soniya|AbortController|setTimeout\(\(\) =>", l)]
os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n".join(hits))
print("\n".join(hits))
