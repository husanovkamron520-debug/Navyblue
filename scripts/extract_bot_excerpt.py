"""Print the Excel-related Mini App contract test (analysis helper, read-only)."""
import ast
import os

src = open("tests/test_supply_chain_mini_app.py", encoding="utf-8").read()
tree = ast.parse(src)
out = []
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and ("excel" in node.name or "import" in node.name or "xlsx" in node.name):
        out.append(f"===== {node.name} ({node.lineno}-{node.end_lineno}) =====\n" + (ast.get_source_segment(src, node) or "")[:3500])
os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written", len(out))
