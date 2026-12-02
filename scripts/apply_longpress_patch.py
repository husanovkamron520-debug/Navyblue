"""One-time patch:
1. Role read-boundaries for company members in the bot menu (no procurement/logistics data for roles without read rights).
2. POST /sc-api/v1/inventory/adjust: quick stock correction (+50 / -10 / 90) as a recorded in/out movement.
3. Mini App: press-and-hold a product -> sheet (change quantity / select). Selection checkboxes appear only in selection mode.
Each file is patched independently and all-or-nothing.
"""

status = []


def rep(s, old, new):
    found = s.count(old)
    if found != 1:
        raise SystemExit(f"anchor matched {found} times (expected 1): {old[:70]!r}")
    return s.replace(old, new)


def patch_file(path, fn):
    try:
        s = open(path, encoding="utf-8").read()
        new = fn(s)
        if new == s:
            status.append(f"{path}: already applied")
            return
        open(path, "w", encoding="utf-8").write(new)
        status.append(f"{path}: OK")
    except SystemExit as exc:
        status.append(f"{path}: FAILED - {exc}")
    except Exception as exc:  # noqa: BLE001
        status.append(f"{path}: FAILED - {exc!r}")


# ---------------------------------------------------------------- supply_chain.py: role read boundaries
def patch_supply_chain(s):
    if "_hide_unreadable_sections" in s:
        return s
    old = "    snapshot = _normalize_snapshot(_copy.deepcopy(tctx.snapshot))\n    token = _TENANT_CTX.set({\n"
    new = ("    snapshot = _normalize_snapshot(_copy.deepcopy(tctx.snapshot))\n"
           "    _hide_unreadable_sections(snapshot, store, tctx.role)\n"
           "    token = _TENANT_CTX.set({\n")
    s = rep(s, old, new)
    helper = '''def _hide_unreadable_sections(snapshot: dict[str, Any], store: Any, role: str) -> None:
    """Role read boundary: sections the role may not read are replaced by empty defaults (same rule as the Mini App)."""
    import copy as _copy
    allowed = getattr(store, "WRITE_ROLES", {}).get(role, set())
    defaults = _empty()
    for keys, permission in ((("orders", "suppliers"), "procurement.read"), (("vehicles", "shipments"), "logistics.read")):
        if "*" in allowed or permission in allowed:
            continue
        for key in keys:
            snapshot[key] = _copy.deepcopy(defaults[key])


'''
    return rep(s, "\nasync def _company_dispatch(handler, update, context, kind: str):\n",
               "\n" + helper + "async def _company_dispatch(handler, update, context, kind: str):\n")


# ---------------------------------------------------------------- bot.py: adjust endpoint
BOT_HELPERS = r'''def _sc_apply_inventory_adjust(snapshot, payload, actor_id):
    """Quick stock correction recorded as an in/out movement. mode=delta (+50 / -10) or mode=set (90)."""
    if not isinstance(snapshot, dict) or not isinstance(payload, dict):
        raise ValueError("JSON object talab qilinadi.")
    products = snapshot.get("products")
    if not isinstance(products, dict):
        raise ValueError("Mahsulotlar ro'yxati noto'g'ri.")
    sku = payload.get("sku")
    if not isinstance(sku, str) or not sku.strip() or len(sku.strip()) > 128:
        raise ValueError("SKU noto'g'ri.")
    key = next((k for k in products if str(k).casefold() == sku.strip().casefold()), None)
    if key is None or not isinstance(products[key], dict):
        raise ValueError("Mahsulot topilmadi (u arxivlangan yoki o'chirilgan bo'lishi mumkin).")
    product = products[key]
    mode = payload.get("mode")
    value = payload.get("value")
    if mode not in ("delta", "set") or isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Miqdor yoki amal turi noto'g'ri.")
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")) or abs(value) > 1e9:
        raise ValueError("Miqdor noto'g'ri.")
    raw_current = product.get("quantity")
    current = float(raw_current) if isinstance(raw_current, (int, float)) and not isinstance(raw_current, bool) else None
    if mode == "set":
        if value < 0:
            raise ValueError("Miqdor manfiy bo'lishi mumkin emas.")
        new_quantity = value
    else:
        if current is None:
            raise ValueError("Joriy miqdor noma'lum: aniq miqdorni kiriting (masalan 90).")
        new_quantity = current + value
        if new_quantity < -1e-9:
            raise ValueError("Omborda yetarli emas: %g bor." % current)
    base = current if current is not None else 0.0
    diff = new_quantity - base
    if abs(diff) < 1e-9:
        return {"changed": False, "sku": str(key), "before": current, "after": new_quantity}
    movements = snapshot.setdefault("movements", [])
    if not isinstance(movements, list):
        raise ValueError("Kirim-chiqim ro'yxati noto'g'ri.")
    stamp = supply_chain._now()
    note = str(payload.get("note") or "").strip()[:120] or ("Qo'lda tuzatish: %g -> %g" % (base, new_quantity))
    product["quantity"] = round(new_quantity, 6)
    product["updated_at"] = stamp
    movements.append({"id": uuid.uuid4().hex[:12], "sku": product.get("sku", key),
                      "type": "in" if diff > 0 else "out", "quantity": round(abs(diff), 6),
                      "note": note, "created_at": stamp, "adjustment": mode, "actor": str(actor_id)})
    return {"changed": True, "sku": str(key), "before": current, "after": product["quantity"],
            "type": "in" if diff > 0 else "out"}


def _sc_adjust_inventory_legacy(payload, request_hash):
    """Owner (non-company) dataset: same serialized JSONB-CAS writer as bulk/archive."""
    if not USE_DB:
        raise sc_persistence.PersistenceError("Miqdorni o'zgartirish uchun Supabase saqlash xizmati kerak.")

    def mutate(snapshot):
        return _sc_apply_inventory_adjust(snapshot, payload, "owner-mini-app")

    with _storage_save_lock:
        result = _get_sc_commit_adapter().commit(
            expected_version=payload["expected_version"], operation_id=payload["operation_id"],
            request_hash=request_hash, mutate=mutate)
        try:
            latest = _sc_storage_load()
        except Exception:
            with _cache_lock:
                _cache.pop(_SC_STORAGE_KEY, None)
        else:
            with _cache_lock:
                _cache[_SC_STORAGE_KEY] = copy.deepcopy(latest)
        return result


'''

BOT_METHOD = r'''        def _sc_inventory_adjust(self):
            if not _SC_STORAGE_READY.is_set():
                self._sc_error("not_ready", "Ma'lumotlar bazasi hali tayyor emas.", 503)
                return
            tenant_context = self._sc_tenant_context("movement.write")
            if tenant_context is False:
                return
            is_tenant_request = tenant_context is not None
            if not is_tenant_request and (
                    not OWNER_CHAT_ID
                    or not _SC_SESSIONS.authenticate(self._sc_bearer(), OWNER_CHAT_ID)):
                self._sc_error("unauthorized", "Sessiya yaroqsiz yoki muddati tugagan.", 401)
                return
            if not _SC_API_LIMITER.allow("write"):
                self._sc_error("rate_limited", "So'rovlar limiti tugadi.", 429)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 4096 or "application/json" not in self.headers.get("Content-Type", "").lower():
                    self._sc_error("invalid_request", "JSON so'rov hajmi yoki formati noto'g'ri.", 400)
                    return
                raw = self.rfile.read(length)
                if len(raw) != length:
                    self._sc_error("invalid_request", "So'rov to'liq kelmadi.", 400)
                    return
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON object talab qilinadi.")
                expected = payload.get("expected_version")
                operation_id = payload.get("operation_id")
                if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
                    raise ValueError("Ma'lumot versiyasi noto'g'ri.")
                if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", operation_id):
                    raise ValueError("Amal identifikatori noto'g'ri.")
                request_hash = hashlib.sha256(json.dumps(
                    {"action": "inventory_adjust", "sku": str(payload.get("sku")).strip().casefold(),
                     "mode": payload.get("mode"), "value": payload.get("value"),
                     "note": str(payload.get("note") or "")[:120], "expected_version": expected},
                    sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8")).hexdigest()
                if is_tenant_request:
                    mutation = sc_tenants.TenantStore(_db_request).mutate_snapshot(
                        tenant_context["company_id"], tenant_context["user_id"], "movement.write",
                        lambda snapshot: _sc_apply_inventory_adjust(snapshot, payload, tenant_context["user_id"]),
                        expected_version=expected, operation_id=operation_id, request_hash=request_hash)
                    result = {"data": mutation["result"], "data_version": mutation["version"],
                              "replayed": mutation.get("replayed", False)}
                else:
                    result = {"data": _sc_adjust_inventory_legacy(payload, request_hash)}
                self._sc_json({"data": result, "meta": {"request_id": uuid.uuid4().hex}, "error": None})
            except sc_tenants.TenantOperationConflict as exc:
                self._sc_error("idempotency_conflict", str(exc), 409)
            except sc_tenants.SnapshotVersionConflict:
                self._sc_error("version_conflict", "Ma'lumotlar o'zgargan. Sahifani yangilab qayta urinib ko'ring.", 409)
            except sc_persistence.VersionConflict:
                self._sc_error("version_conflict", "Ma'lumotlar o'zgargan. Sahifani yangilab qayta urinib ko'ring.", 409)
            except (sc_tenants.PermissionDenied, sc_tenants.MembershipRequired):
                self._sc_error("forbidden", "Bu amal uchun ruxsat berilmagan.", 403)
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._sc_error("invalid_request", str(exc) or "So'rov noto'g'ri.", 400)
            except sc_persistence.CommitOutcomeUnknown:
                self._sc_error("outcome_unknown", "Natija tasdiqlanmadi. Qayta urinishdan oldin omborni yangilang.", 503)
            except sc_persistence.PersistenceError as exc:
                self._sc_error("storage_error", str(exc), 503)
            except Exception:
                logger.exception("Supply Chain inventory adjust endpoint failed")
                self._sc_error("internal_error", "Ichki server xatosi.", 500)

'''


def patch_bot(s):
    if "_sc_apply_inventory_adjust" in s:
        return s
    s = rep(s, "def _sc_apply_inventory_bulk(snapshot, payload, actor_id):\n", BOT_HELPERS + "def _sc_apply_inventory_bulk(snapshot, payload, actor_id):\n")
    s = rep(s, "        def _sc_inventory_bulk(self):\n", BOT_METHOD + "        def _sc_inventory_bulk(self):\n")
    s = rep(s, '            if parsed.path == "/sc-api/v1/inventory/bulk":\n',
            '            if parsed.path == "/sc-api/v1/inventory/adjust":\n                self._sc_inventory_adjust()\n                return\n'
            '            if parsed.path == "/sc-api/v1/inventory/bulk":\n')
    return s


# ---------------------------------------------------------------- Mini App HTML
CSS_ADD = r'''    #inventory-view:not(.selecting) .selcol,#inventory-view:not(.selecting) .select-row,#inventory-view:not(.selecting) #bulkbar,#inventory-view:not(.selecting) #bulk-status{display:none}
    .product-card,#inventory-table tr{-webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
    .sheet{position:fixed;inset:0;background:rgba(16,35,63,.45);display:flex;align-items:flex-end;justify-content:center;z-index:50}
    .sheet[hidden]{display:none}
    .sheet-card{width:100%;max-width:520px;background:#fff;border-radius:20px 20px 0 0;padding:18px 18px calc(18px + env(safe-area-inset-bottom,0px));display:grid;gap:10px}
    .sheet-title{font-size:17px;font-weight:750;color:var(--navy)}
    .sheet-menu{display:flex;gap:8px;flex-wrap:wrap}.sheet-menu button{flex:1;min-width:130px}
    .sheet input{width:100%;border:1px solid var(--line);border-radius:11px;padding:12px;font-size:16px;margin-top:5px}
    .adj-preview{font-size:15px;font-weight:700;color:var(--navy);min-height:22px}.adj-preview.bad{color:var(--red)}
    @media(min-width:761px){.sheet{align-items:center}.sheet-card{border-radius:20px}}
'''

SHEET_HTML = r'''<div id="sheet" class="sheet" hidden role="dialog" aria-modal="true"><div class="sheet-card">
  <div class="sheet-title" id="sheet-title"></div><div class="muted" id="sheet-sub"></div>
  <div class="sheet-menu" id="sheet-menu"><button class="retry" id="sheet-edit" type="button">✏️ Miqdorni o‘zgartirish</button><button class="retry" id="sheet-select" type="button">☑️ Tanlash</button><button class="retry" id="sheet-close" type="button">Yopish</button></div>
  <div id="sheet-edit-panel" hidden>
    <label class="kpi-label">Yangi miqdor yoki o‘zgarish<input id="adj-value" inputmode="text" autocomplete="off" placeholder="masalan: +50, -10 yoki 90"></label>
    <div class="adj-preview" id="adj-preview"></div>
    <label class="kpi-label">Izoh (ixtiyoriy)<input id="adj-note" maxlength="120" autocomplete="off"></label>
    <div class="sheet-menu" style="margin-top:8px"><button class="retry" id="adj-save" type="button">Saqlash</button><button class="retry" id="adj-cancel" type="button">Bekor qilish</button></div>
  </div>
</div></div>
<section id="print-area"'''

SHEET_JS = r'''  let pressTimer=null,pressStart=null,suppressClickUntil=0,sheetSku="",sheetName="";
  function canEditStock(){return !tenantMode||["owner","admin","warehouse"].includes(tenantRole);}
  function cancelPress(){if(pressTimer){clearTimeout(pressTimer);pressTimer=null;}}
  function rowOf(event){return event.target&&event.target.closest?event.target.closest("tr[data-sku],.product-card[data-sku]"):null;}
  function isControl(event){return !!(event.target&&event.target.closest&&event.target.closest("button,input,label,a,select"));}
  function toggleSku(sku){
    const box=[...document.querySelectorAll("input.sel[data-sku]")].find(b=>b.dataset.sku===sku&&!b.disabled);
    if(box){box.checked=!box.checked;box.dispatchEvent(new Event("change"));}
  }
  function openProductSheet(sku,name){
    sheetSku=sku;sheetName=name;
    $("sheet-title").textContent=name;$("sheet-sub").textContent=sku;
    $("sheet-menu").hidden=false;$("sheet-edit-panel").hidden=true;
    $("sheet-edit").disabled=!canEditStock();
    $("sheet-edit").title=canEditStock()?"":"Sizda miqdorni o‘zgartirish huquqi yo‘q";
    $("sheet").hidden=false;
  }
  function closeSheet(){$("sheet").hidden=true;$("adj-value").value="";$("adj-note").value="";$("adj-preview").textContent="";$("adj-preview").className="adj-preview";}
  function parseAdjust(raw,current){
    const text=String(raw||"").trim().replace(/\s+/g,"").replace(",",".");
    if(!text)return {error:""};
    const m=text.match(/^([+\-=]?)(\d+(?:\.\d+)?)$/);
    if(!m)return {error:"Faqat raqam yozing: +50, -10 yoki 90"};
    const num=Number(m[2]);
    if(!Number.isFinite(num))return {error:"Raqam noto‘g‘ri"};
    if(m[1]==="+"||m[1]==="-"){
      const delta=m[1]==="-"?-num:num;
      if(!Number.isFinite(current))return {error:"Joriy miqdor noma’lum: aniq miqdorni yozing (masalan 90)"};
      const after=current+delta;
      if(after<0)return {error:"Omborda yetarli emas: "+fmt(current,2)+" bor"};
      return {mode:"delta",value:delta,after};
    }
    return {mode:"set",value:num,after:num};
  }
  function previewAdjust(){
    const item=inventoryBySku[sheetSku];const current=item&&item.quantity!=null?Number(item.quantity):NaN;
    const parsed=parseAdjust($("adj-value").value,current);
    const box=$("adj-preview");
    if(parsed.error){box.textContent=parsed.error;box.className="adj-preview bad";return;}
    if(!parsed.mode){box.textContent="";box.className="adj-preview";return;}
    box.textContent=(Number.isFinite(current)?fmt(current,2):"?")+" → "+fmt(parsed.after,2)+" "+((item&&item.unit)||"");
    box.className="adj-preview";
  }
  async function saveAdjust(){
    const item=inventoryBySku[sheetSku];const current=item&&item.quantity!=null?Number(item.quantity):NaN;
    const parsed=parseAdjust($("adj-value").value,current);
    if(parsed.error||!parsed.mode){$("adj-preview").textContent=parsed.error||"Qiymat yozing";$("adj-preview").className="adj-preview bad";return;}
    const button=$("adj-save");button.disabled=true;
    try{
      const operationId=(window.crypto&&crypto.randomUUID)?crypto.randomUUID():("adj-"+Date.now()+"-"+Math.random().toString(36).slice(2,10));
      await api("/sc-api/v1/inventory/adjust",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({sku:sheetSku,mode:parsed.mode,value:parsed.value,note:$("adj-note").value.trim().slice(0,120),expected_version:inventoryVersion,operation_id:operationId})});
      closeSheet();
      try{if(tg&&tg.HapticFeedback)tg.HapticFeedback.notificationOccurred("success");}catch(_){}
      await refreshAll();if(currentView==="inventory")await loadInventory();
    }catch(error){$("adj-preview").textContent="Saqlanmadi: "+error.message;$("adj-preview").className="adj-preview bad";}
    finally{button.disabled=false;}
  }
  function bindLongPress(container){
    container.addEventListener("pointerdown",event=>{
      if(event.pointerType==="mouse"&&event.button!==0)return;
      if(isControl(event))return;
      const row=rowOf(event);if(!row)return;
      pressStart={x:event.clientX,y:event.clientY};cancelPress();
      pressTimer=setTimeout(()=>{
        pressTimer=null;suppressClickUntil=Date.now()+700;
        try{if(navigator.vibrate)navigator.vibrate(15);}catch(_){}
        openProductSheet(row.dataset.sku,row.dataset.name||row.dataset.sku);
      },550);
    });
    ["pointerup","pointercancel","pointerleave"].forEach(name=>container.addEventListener(name,cancelPress));
    container.addEventListener("pointermove",event=>{if(pressStart&&(Math.abs(event.clientX-pressStart.x)>10||Math.abs(event.clientY-pressStart.y)>10))cancelPress();});
    container.addEventListener("contextmenu",event=>{
      const row=rowOf(event);if(!row)return;
      event.preventDefault();cancelPress();suppressClickUntil=Date.now()+700;
      openProductSheet(row.dataset.sku,row.dataset.name||row.dataset.sku);
    });
    container.addEventListener("click",event=>{
      if(Date.now()<suppressClickUntil){event.stopPropagation();event.preventDefault();return;}
      if($("inventory-view").classList.contains("selecting")&&!isControl(event)){
        const row=rowOf(event);
        if(row){event.stopPropagation();event.preventDefault();toggleSku(row.dataset.sku);}
      }
    },true);
  }
  async function archiveInventoryProduct(sku,name){'''

SHEET_LISTENERS = r'''  bindLongPress($("inventory-table"));bindLongPress($("inventory-mobile"));
  $("sheet-close").addEventListener("click",closeSheet);
  $("sheet").addEventListener("click",event=>{if(event.target===$("sheet"))closeSheet();});
  $("sheet-edit").addEventListener("click",()=>{$("sheet-menu").hidden=true;$("sheet-edit-panel").hidden=false;$("adj-value").focus();previewAdjust();});
  $("adj-cancel").addEventListener("click",closeSheet);
  $("adj-value").addEventListener("input",previewAdjust);
  $("adj-save").addEventListener("click",saveAdjust);
  $("sheet-select").addEventListener("click",()=>{
    selectedSkus.add(sheetSku);selectingMode=true;
    document.querySelectorAll("input.sel[data-sku]").forEach(b=>{if(b.dataset.sku===sheetSku)b.checked=true;});
    closeSheet();updateBulkBar();
  });
  $("prev").addEventListener("click",()=>{if(page>1){page--;'''


def patch_html(s):
    if "bindLongPress" in s:
        return s
    s = rep(s, "    #print-area{display:none}\n", CSS_ADD + "    #print-area{display:none}\n")
    s = rep(s, '<section id="print-area"', SHEET_HTML)
    s = rep(s, '      <div class="bulkbar" id="bulkbar">',
            '      <div class="muted" id="long-hint" style="font-size:12px;margin:0 0 8px">Mahsulotni bosib turing: miqdorni o‘zgartirish yoki tanlash.</div>\n      <div class="bulkbar" id="bulkbar">')
    s = rep(s, '<th><input type="checkbox" id="select-page" class="sel" aria-label="Sahifadagilarni belgilash"></th>',
            '<th class="selcol"><input type="checkbox" id="select-page" class="sel" aria-label="Sahifadagilarni belgilash"></th>')
    s = rep(s, 'const selectCell=el("td","");selectCell.append(makeSelectBox(p.sku));',
            'const selectCell=el("td","selcol");selectCell.append(makeSelectBox(p.sku));')
    s = rep(s, 'tr.classList.add("clickable-row");',
            'tr.classList.add("clickable-row");tr.dataset.sku=p.sku;tr.dataset.name=p.name||p.sku;inventoryBySku[p.sku]=p;')
    s = rep(s, "c.prepend(pick);return c;", "c.dataset.sku=p.sku;c.dataset.name=p.name||p.sku;c.prepend(pick);return c;")
    s = rep(s, "const selectedSkus=new Set();let selectAllMode=false,inventoryTotal=0,bulkBusy=false;",
            "const selectedSkus=new Set();let selectAllMode=false,inventoryTotal=0,bulkBusy=false,selectingMode=false;const inventoryBySku={};")
    s = rep(s, '$("bulk-clear").hidden=count===0;', '$("bulk-clear").hidden=!(selectingMode||count>0);')
    s = rep(s, 'pageBox.checked=boxes.length>0&&boxes.every(b=>b.checked);\n  }\n  function clearSelection(){\n    selectedSkus.clear();selectAllMode=false;\n',
            'pageBox.checked=boxes.length>0&&boxes.every(b=>b.checked);\n    $("inventory-view").classList.toggle("selecting",selectingMode||selectedSkus.size>0||selectAllMode);\n  }\n  function clearSelection(){\n    selectedSkus.clear();selectAllMode=false;selectingMode=false;\n')
    s = rep(s, '      selectedSkus.clear();selectAllMode=false;\n      $("bulk-status").textContent=(action==="delete"?',
            '      selectedSkus.clear();selectAllMode=false;selectingMode=false;\n      $("bulk-status").textContent=(action==="delete"?')
    s = rep(s, "  async function archiveInventoryProduct(sku,name){", SHEET_JS)
    s = rep(s, '  $("prev").addEventListener("click",()=>{if(page>1){page--;', SHEET_LISTENERS)
    return s


patch_file("supply_chain.py", patch_supply_chain)
patch_file("bot.py", patch_bot)
patch_file("supply_chain_mini_app.html", patch_html)
print("\n".join(status))
