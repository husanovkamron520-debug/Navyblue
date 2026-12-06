"""One-time patch: Excel import reads numbers correctly (no 1000x price errors) and warns about suspicious prices.

* .xlsx cells are read as real numbers (raw:true) instead of display-formatted text ("13,500" -> 13.5 bug).
* Text numbers are parsed with thousands/decimal heuristics: "13,500", "13 500", "1.234,56", "1,234.56".
* The preview warns when prices change by 100x or more and asks for an extra confirmation.
* Confirm button: progress/success/failure is shown in view (scroll + notice).
"""
import re

status = []


def rep(s, old, new):
    found = s.count(old)
    if found != 1:
        raise SystemExit(f"anchor matched {found} times (expected 1): {old[:70]!r}")
    return s.replace(old, new)


NEW_EXCEL_NUMBER = '''function excelNumber(raw){
    if(raw==null)return null;
    if(typeof raw==="number")return Number.isFinite(raw)?raw:null;
    let s=String(raw).trim().replace(/[\\s\\u00a0\\u202f]/g,"");
    if(!s)return null;
    if(/^-?\\d{1,3}(,\\d{3})+(\\.\\d+)?$/.test(s))s=s.replace(/,/g,"");
    else if(/^-?\\d{1,3}(\\.\\d{3})+(,\\d+)?$/.test(s))s=s.replace(/\\./g,"").replace(",",".");
    else s=s.replace(",",".");
    if(!/^-?(\\d+\\.?\\d*|\\.\\d+)$/.test(s))return null;
    const value=Number(s);
    return Number.isFinite(value)?value:null;
  }
'''


def patch_html(s):
    if "importPriceSuspects" in s:
        return s
    # 1) real numeric values from .xlsx
    s = rep(s, 'XLSX.utils.sheet_to_json(sheet,{header:1,defval:"",raw:false,blankrows:false})',
            'XLSX.utils.sheet_to_json(sheet,{header:1,defval:"",raw:true,blankrows:false})')
    # 2) robust number parsing
    pattern = re.compile(r"function excelNumber\(raw\)\{.*?\n  \}\n", re.S)
    if len(pattern.findall(s)) != 1:
        raise SystemExit("excelNumber function not found exactly once")
    s = pattern.sub(lambda m: NEW_EXCEL_NUMBER, s, count=1)
    # 3) suspicious price warning
    s = rep(s, "  async function renderImportDiff(rows){",
            "  let importPriceSuspects=0;\n  async function renderImportDiff(rows){")
    s = rep(s, 'const root=$("excel-diff");root.replaceChildren();',
            'const root=$("excel-diff");root.replaceChildren();\n'
            '      importPriceSuspects=importRows.filter(r=>{const o=inventoryBaseline.get(r.sku.toLocaleLowerCase());const oc=o?Number(o.unit_cost):0;return oc>0&&r.unit_cost!=null&&r.unit_cost>0&&(r.unit_cost/oc<=0.01||r.unit_cost/oc>=100);}).length;\n'
            '      if(importPriceSuspects>0){const warn=el("div","alert error","⚠ "+fmt(importPriceSuspects)+" ta mahsulotda narx 100 baravardan ko‘p o‘zgaryapti (masalan 14 500 → 14,5). Fayldagi narx ustuni yoki birligi (ming so‘m?) noto‘g‘ri bo‘lishi mumkin. Tasdiqlashdan oldin tekshiring.");root.append(warn);}')
    s = rep(s, 'async function confirmInventoryImport(){\n    if(!importRows.length||importVersion==null||!$("excel-confirm-check").checked)return;\n',
            'async function confirmInventoryImport(){\n    if(!importRows.length||importVersion==null||!$("excel-confirm-check").checked)return;\n'
            '    if(importPriceSuspects>0&&!confirm("Diqqat: "+importPriceSuspects+" ta mahsulotda narx 100 baravardan ko‘p o‘zgaryapti (masalan 14 500 → 14,5). Narx ustuni yoki formati noto‘g‘ri bo‘lishi mumkin. Baribir saqlaysizmi?"))return;\n')
    # 4) confirm button feedback
    s = rep(s, 'button.disabled=true;button.textContent="Saqlanmoqda…";',
            'button.disabled=true;button.textContent="Saqlanmoqda…";try{$("excel-import-status").scrollIntoView({behavior:"smooth",block:"center"});}catch(_){}')
    s = rep(s, '$("excel-import-status").textContent="Import bajarilmadi: "+error.message+" Sahifani yangilab, faylni qayta tekshiring.";',
            '$("excel-import-status").textContent="Import bajarilmadi: "+error.message+" Sahifani yangilab, faylni qayta tekshiring.";\n      showNotice("Import bajarilmadi",error.message,false);')
    return s


try:
    path = "supply_chain_mini_app.html"
    s = open(path, encoding="utf-8").read()
    new = patch_html(s)
    if new == s:
        status.append(f"{path}: already applied")
    else:
        open(path, "w", encoding="utf-8").write(new)
        status.append(f"{path}: OK")
except SystemExit as exc:
    status.append(f"supply_chain_mini_app.html: FAILED - {exc}")
print("\n".join(status))
