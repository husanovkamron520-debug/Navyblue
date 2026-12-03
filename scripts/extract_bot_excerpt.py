"""Print do_GET of the HTTP handler to verify the chart script route (analysis helper, read-only)."""
import ast
import os

src = open("bot.py", encoding="utf-8").read()
tree = ast.parse(src)
out = []
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == "do_GET":
        seg = ast.get_source_segment(src, node) or ""
        out.append(f"===== do_GET ({node.lineno}-{node.end_lineno}, {len(seg)} chars) =====\n{seg[:9000]}")
os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written")
