"""Print the bot menu/keyboard code of supply_chain.py (analysis helper, read-only)."""
import ast
import os
import re

src = open("supply_chain.py", encoding="utf-8").read()
tree = ast.parse(src)
out = []
rows = []
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        seg = ast.get_source_segment(src, node) or ""
        if re.search(r"keyboard|menu|home|open_supply|_screen|_dashboard", node.name, re.I) or "InlineKeyboardButton" in seg:
            rows.append((node, seg))
out.append("SUMMARY\n" + "\n".join(f"{n.name} {n.lineno}-{n.end_lineno} size {len(s)}" for n, s in rows))
budget = 70000
for node, seg in rows:
    if re.search(r"keyboard|home|open_supply|_menu", node.name, re.I) and len(seg) <= 6000 and budget > 0:
        out.append(f"\n===== {node.name} ({node.lineno}-{node.end_lineno}) =====\n{seg}")
        budget -= len(seg)

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n".join(out))
print("written", sum(len(x) for x in out))
