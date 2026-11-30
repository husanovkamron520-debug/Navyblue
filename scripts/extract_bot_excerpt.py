"""Print /start, command registrations and company-selection helpers (analysis helper, read-only)."""
import ast
import os
import re

out = []
budget = 80000


def add(title, body):
    global budget
    chunk = f"\n===== {title} =====\n{body}\n"
    chunk = chunk[:max(0, budget)]
    budget -= len(chunk)
    out.append(chunk)


src = open("bot.py", encoding="utf-8").read()
tree = ast.parse(src)
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in ("start_command", "start", "ai_command", "ai_cmd", "cmd_ai"):
        seg = ast.get_source_segment(src, node) or ""
        add(f"bot.py::{node.name} ({node.lineno}-{node.end_lineno}, {len(seg)} chars)", seg[:7000])

lines = src.split("\n")
hits = [f"{i + 1}: {l.strip()[:170]}" for i, l in enumerate(lines)
        if re.search(r'CommandHandler\(\s*"(start|ai|supply|sc|menu|help)"|CommandHandler\(\["', l)]
add("bot.py CommandHandler registrations", "\n".join(hits[:40]))

msrc = open("supply_chain_telegram_tenants.py", encoding="utf-8").read()
mtree = ast.parse(msrc)
names = []
for node in mtree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        seg = ast.get_source_segment(msrc, node) or ""
        names.append((node, seg))
add("tenants module functions", "\n".join(f"{n.name} {n.lineno}-{n.end_lineno} size {len(s)}" for n, s in names))
for node, seg in names:
    if re.search(r"select|active|companies|list|resolve|register|context|start|memberships", node.name, re.I) and len(seg) <= 3500:
        add(f"tenants::{node.name}", seg)

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("".join(out))
print("written", sum(len(x) for x in out))
