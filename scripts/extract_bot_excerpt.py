"""Print the failing initData test and related lines (analysis helper, read-only)."""
import ast
import os
import re

out = []
src = open("tests/test_supply_chain_api.py", encoding="utf-8").read()
tree = ast.parse(src)
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in (
            "test_expired_init_data_is_rejected", "setUp", "_signed_init_data", "signed_init_data"):
        out.append(f"===== {node.name} ({node.lineno}-{node.end_lineno}) =====\n" + (ast.get_source_segment(src, node) or ""))
for path in ("tests/test_supply_chain_api.py", "tests/test_tenant_sessions.py", "tests/test_supply_chain_telegram_tenants.py",
             "tests/test_supply_chain_owner_boundary.py"):
    text = open(path, encoding="utf-8").read().split("\n")
    hits = [f"{path}:{i + 1}: {l.strip()[:150]}" for i, l in enumerate(text)
            if re.search(r"INIT_DATA_MAX_AGE|TTL_SECONDS|max_age|\b600\b|\b601\b|ttl", l)]
    out.append("===== grep " + path + " =====\n" + "\n".join(hits[:25]))

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n".join(out))
print("written")
