"""Print API routing and builder signatures (analysis helper, read-only)."""
import ast
import os
import re

out = []
src = open("bot.py", encoding="utf-8").read()
tree = ast.parse(src)
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in ("_sc_api_get", "_sc_tenant_context", "_sc_tenant_session"):
        seg = ast.get_source_segment(src, node) or ""
        out.append(f"===== bot.py::{node.name} ({len(seg)} chars) =====\n{seg[:9000]}")

api = open("supply_chain_api.py", encoding="utf-8").read()
atree = ast.parse(api)
rows = []
for node in atree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        args = ast.get_source_segment(api, node.args) or ""
        rows.append(f"{node.name}({args}) lines {node.lineno}-{node.end_lineno}")
out.append("===== supply_chain_api.py functions =====\n" + "\n".join(rows))

html = open("supply_chain_mini_app.html", encoding="utf-8").read()
m = re.search(r'<section id="analytics-view".*?</section>', html, re.S)
out.append("===== analytics-view HTML =====\n" + (m.group(0)[:5000] if m else "NOT FOUND"))
for name in ("async function loadAnalytics", "function renderStockChart", "async function tenantAction", "async function activateTenantCompany"):
    start = html.find(name)
    out.append(f"===== {name} (found={start >= 0}) =====\n" + (html[start:start + 3800] if start >= 0 else ""))

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written")
