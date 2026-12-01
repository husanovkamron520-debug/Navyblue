"""Find member-management and permission usage (analysis helper, read-only)."""
import os
import re

out = []


def grep(path, pattern, limit=60):
    lines = open(path, encoding="utf-8").read().split("\n")
    hits = [f"{path}:{i + 1}: {l.strip()[:190]}" for i, l in enumerate(lines) if re.search(pattern, l)]
    out.append(f"===== {path} /{pattern}/ ({len(hits)} hits) =====\n" + "\n".join(hits[:limit]))


grep("bot.py", r"/sc-api/v1/tenant/|tenant_action|\"action\"\s*:\s*\"|action ==|action in \(")
grep("bot.py", r"_sc_tenant_context\(\"|require_permission\(|mutate_snapshot\(|\.read\"|\.write\"|\.delete\"|company\.admin|members")
grep("supply_chain_mini_app.html", r"members|remove|role|tenantAction\(|data-role|Xodim|a.zo|chiqarish")
grep("supply_chain_telegram_tenants.py", r"require_permission|resolve_telegram_tenant_context\(|permissions|\(\"[a-z]+\.[a-z]+\"")
grep("supply_chain_api.py", r"permission|\.read|\.write|role")

os.makedirs("analysis", exist_ok=True)
open("analysis/bot_excerpt.txt", "w", encoding="utf-8").write("\n\n".join(out))
print("written")
