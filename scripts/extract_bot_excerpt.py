"""Print owner-gate and data-access code of supply_chain.py (analysis helper, read-only)."""
import os
import re

lines = open("supply_chain.py", encoding="utf-8").read().split("\n")
out = []


def block(title, start, end):
    out.append(f"\n===== {title} (lines {start}-{end}) =====\n" + "\n".join(f"{i + 1}: {lines[i]}" for i in range(start - 1, min(end, len(lines)))))


block("header/data/save/allowed", 28, 125)
for pat, label in ((r"_LOAD\(|_SAVE\(|DATA_FILE", "LOAD/SAVE/DATA_FILE uses"),
                   (r"_OWNER_ID", "OWNER uses"),
                   (r"_allowed\(", "_allowed uses"),
                   (r"def _serialized|_SC_LOCK|asyncio\.Lock|_lock\b", "locks")):
    hits = [f"{i + 1}: {l.strip()[:160]}" for i, l in enumerate(lines) if re.search(pat, l)]
    out.append(f"\n===== {label} ({len(hits)}) =====\n" + "\n".join(hits[:60]))

for start, end in ((3585, 3600), (3750, 3800)):
    block("region", start, end)

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("".join(out))
print("written", sum(len(x) for x in out))
