"""Print movement/product record handling (analysis helper, read-only)."""
import ast
import os
import re

out = []
budget = 60000


def add(title, body):
    global budget
    chunk = f"\n===== {title} =====\n{body}\n"[:max(0, budget)]
    budget -= len(chunk)
    out.append(chunk)


for path, pat_name, pat_body in (
        ("supply_chain.py", r"movement|apply_in|apply_out|_stock_change|record", r"\[\"movements\"\]\.append|data\[\"movements\"\]|movements\.append"),
        ("supply_chain_api.py", r"detail|movement", r"recent_movements")):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            seg = ast.get_source_segment(src, node) or ""
            if (re.search(pat_name, node.name, re.I) or re.search(pat_body, seg)) and len(seg) <= 4500:
                add(f"{path}::{node.name} ({node.lineno}-{node.end_lineno})", seg)

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("".join(out))
print("written", sum(len(x) for x in out))
