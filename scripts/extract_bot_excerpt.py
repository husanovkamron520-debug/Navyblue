"""Summarize the Telegram-side tenant layer and owner-only gates (analysis helper, read-only)."""
import ast
import os
import re

out = []


def add(title, body):
    out.append(f"\n===== {title} =====\n{body}\n")


def summarize(path, head=5000):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    rows = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = (ast.get_docstring(node) or "").split("\n")[0][:110]
            rows.append(f"{node.name} {node.lineno}-{node.end_lineno} {doc}")
        elif isinstance(node, ast.ClassDef):
            rows.append(f"class {node.name} {node.lineno}-{node.end_lineno}")
        elif isinstance(node, ast.Assign):
            names = [getattr(t, "id", "") for t in node.targets]
            if any(n.isupper() or n.startswith("_") for n in names):
                rows.append("assign " + ",".join(names) + " :: " + (ast.get_source_segment(src, node) or "")[:140].replace("\n", " "))
    add(f"{path} ({len(src)} chars) TOP-LEVEL", "\n".join(rows))
    add(f"{path} HEAD", src[:head])


if os.path.exists("supply_chain_telegram_tenants.py"):
    summarize("supply_chain_telegram_tenants.py", 4500)

for path, pattern in (("supply_chain.py", r"_allowed\(|def install|OWNER|def _data\b|def _save\b|add_handler|_owner_only|def _is_owner|def _guard"),
                      ("bot.py", r"supply_chain_telegram_tenants|sc_telegram_tenants|supply_chain\.install|register_telegram_company")):
    lines = open(path, encoding="utf-8").read().split("\n")
    hits = [f"{i + 1}: {line.strip()[:170]}" for i, line in enumerate(lines) if re.search(pattern, line)]
    add(f"{path} GREP ({len(hits)} hits, first 90)", "\n".join(hits[:90]))

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("".join(out))
print("written", sum(len(x) for x in out))
