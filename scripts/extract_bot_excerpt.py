"""Print the permission required by each GET endpoint (analysis helper, read-only)."""
import ast
import os
import re

src = open("bot.py", encoding="utf-8").read()
tree = ast.parse(src)
out = []
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == "_sc_api_get":
        seg = ast.get_source_segment(src, node) or ""
        lines = seg.split("\n")
        hits = [i for i, l in enumerate(lines) if re.search(r"permission|\.read\"|_sc_tenant_context|analytics|required", l)]
        keep = sorted({j for i in hits for j in range(max(0, i - 1), min(len(lines), i + 3))})
        out.append("===== _sc_api_get (permission-related lines) =====\n" + "\n".join(f"{j + 1}: {lines[j][:170]}" for j in keep[:140]))
os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written")
