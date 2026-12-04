"""SCM Arena — Telegram-native interactive games and teacher reports.

Scores are calculated on the server and persisted through bot.py's storage adapter.
"""
from __future__ import annotations

import time
import threading
import uuid
from datetime import datetime, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

RESULTS_FILE = "scm_arena_results.json"
BTN_ARENA = "🎮 SCM Arena"
BTN_ARENA_RESULTS = "📊 SCM Arena natijalari"

DETECTIVE = [
    ("Do‘konda 180 dona mahsulot bor. Kunlik talab 30 dona, yetkazish muddati 4 kun, xavfsizlik zaxirasi 30 dona. Yetkazib beruvchidan yana 20 dona yo‘lda va u 2 kunda keladi. Qayta buyurtma nuqtasi va joriy holatni hisobga olib, eng to‘g‘ri qaror qaysi?",
     ["Hozir 30 dona buyurtma berish kerak, chunki zaxira 180 dan kam",
      "Hozircha kutish kerak: zaxira pozitsiyasi 200 dona, ROP esa 150 dona",
      "Darhol 150 dona buyurtma berish kerak",
      "Yo‘ldagi 20 donani hisobga olmasdan 30 dona buyurtma berish kerak"], 1,
     "ROP = 30 × 4 + 30 = 150. Zaxira pozitsiyasi = 180 + 20 = 200. U ROPdan yuqori, shuning uchun hozir buyurtma shart emas."),
    ("Kunlik talab 50 dona, yetkazish muddati 3 kun, xavfsizlik zaxirasi 40 dona. Omborda 175 dona bor, 15 dona buyurtma ertaga kelishi tasdiqlangan. Qanday qaror to‘g‘ri?",
     ["Buyurtma berish kerak: zaxira pozitsiyasi 190 dona, ROP 190 dona",
      "Kutish kerak: ombordagi 175 dona yetarli",
      "Buyurtma berish kerak emas, chunki yo‘ldagi tovar hisoblanmaydi",
      "50 dona buyurtma berish kerak"], 0,
     "ROP = 50 × 3 + 40 = 190. Zaxira pozitsiyasi = 175 + 15 = 190. Pozitsiya ROPga teng bo‘lgani uchun buyurtma berish vaqti keldi."),
    ("Bir xil 1 000 dona mahsulot uchun ikki yetkazib beruvchi taklif berdi. A: dona narxi 8 000 so‘m, nuqson ulushi 8%; B: dona narxi 8 500 so‘m, nuqson ulushi 2%. Har bir nuqsonli mahsulotni qayta ishlash 3 000 so‘m turadi. Faqat shu xarajatlarni hisoblasak, qaysi taklif arzon?",
     ["A — jami 8 240 000 so‘m",
      "B — jami 8 560 000 so‘m",
      "A — jami 8 800 000 so‘m",
      "Ikkalasi teng"], 0,
     "A: 8 000 000 + (80 × 3 000) = 8 240 000. B: 8 500 000 + (20 × 3 000) = 8 560 000. Berilgan xarajatlar bo‘yicha A arzonroq."),
    ("Omborda 10 ta buyurtma jo‘natildi: 7 tasi to‘liq va vaqtida, 2 tasi to‘liq ammo kech, 1 tasi vaqtida yetib borgan, lekin mahsulot yetishmagan. OTIF ko‘rsatkichi qancha?",
     ["100%", "90%", "70%", "80%"], 2,
     "OTIF buyurtma ham vaqtida, ham to‘liq bajarilganini hisoblaydi. Faqat 7/10 buyurtma ikkala shartni bajargan: 70%."),
    ("Mahsulotning haftalik talabi 100, 100, 100, 200 dona bo‘ldi. Reja har hafta 100 dona buyurtma berishga asoslangan. Yetkazish muddati 1 hafta. Eng katta xavf qaysi va qanday javob ma’qul?",
     ["Ortiqcha zaxira; buyurtmani butunlay to‘xtatish",
      "Talab o‘zgaruvchan; prognozni yangilab, xavfsizlik zaxirasi yoki moslashuvchan yetkazishni ko‘rib chiqish",
      "Yetkazib beruvchi narxini pasaytirish",
      "Faqat ombor maydonini kengaytirish"], 1,
     "Talabning keskin o‘zgarishi oddiy o‘rtacha reja bilan stockout xavfini oshiradi. Prognoz va bufer siyosati qayta ko‘riladi."),
]

MILLIONAIRE = [
    ("Yillik talab 1 200 dona, har bir buyurtmani rasmiylashtirish xarajati 50 000 so‘m, bir dona mahsulotni yil davomida saqlash xarajati 2 000 so‘m. EOQ taxminan qancha?",
     ["120 dona", "200 dona", "245 dona", "300 dona"], 2,
     "EOQ = √(2DS/H) = √(2×1 200×50 000/2 000) = √60 000 ≈ 245 dona."),
    ("Oxirgi uch oyda sotuv 80, 100 va 120 dona bo‘ldi. Prognoz uchun mos ravishda 20%, 30% va 50% og‘irlik berildi (eng yangi oyga 50%). Keyingi oy prognozi qancha?",
     ["100 dona", "104 dona", "106 dona", "110 dona"], 2,
     "80×0,2 + 100×0,3 + 120×0,5 = 16 + 30 + 60 = 106 dona."),
    ("Ishlab chiqarish liniyasida A jarayon soatiga 40 dona, B jarayon 25 dona, C jarayon 35 dona tayyorlaydi. Buyurtma 30 dona/soat talab qilmoqda. Qaysi xulosa to‘g‘ri?",
     ["Liniya 35 dona/soat ishlab chiqaradi",
      "B jarayoni cheklovchi bo‘g‘in; umumiy oqim 25 dona/soatdan oshmaydi",
      "A jarayoni sekinligi sabab ishlab chiqarish to‘xtaydi",
      "Uch jarayon quvvatini qo‘shib, 100 dona/soat deb olish kerak"], 1,
     "Ketma-ket jarayonda umumiy quvvat eng past quvvatli bosqich bilan cheklanadi: 25 dona/soat."),
    ("Omborda 240 dona mahsulot bor. Kunlik talab 40 dona, yetkazish muddati 4 kun, xavfsizlik zaxirasi 40 dona. Qayta buyurtma nuqtasi 200 dona. Hozir qanday qaror to‘g‘ri?",
     ["Darhol buyurtma berish kerak, chunki zaxira 240 dona",
      "Hozircha kutish kerak; 40 dona sotilgach zaxira 200 ga tushadi va buyurtma beriladi",
      "200 dona qo‘shimcha buyurtma berish kerak",
      "Xavfsizlik zaxirasini hisobga olmaslik kerak"], 1,
     "ROP = 40×4+40 = 200 dona. Joriy zaxira 240, ya’ni ROPdan 40 dona yuqori. Kuniga 40 dona sotilsa, bir kundan keyin buyurtma nuqtasiga yetadi."),
    ("Transport A 1 kunda 1 000 000 so‘mga yetkazadi. Transport B 2 kunda 700 000 so‘mga yetkazadi. Kechikishning har bir kuni uchun mijozga 200 000 so‘m jarima to‘lanadi. 1 kunlik muddat qat’iy bo‘lsa, qaysi tanlovning jami xarajati past?",
     ["A — 1 000 000 so‘m", "B — 900 000 so‘m", "B — 700 000 so‘m", "Ikkalasi teng"], 1,
     "Muddat qat’iy bo‘lgani uchun B bir kun kechikadi: 700 000 + 200 000 = 900 000 so‘m. Bu A narxidan arzon, demak berilgan ma’lumot bo‘yicha B 900 000 so‘m bilan arzonroq."),
    ("Mahsulotning o‘rtacha kunlik talabi 20 dona, yetkazish muddati 5 kun. Talab o‘zgarmasa, lead time talabini qoplash uchun qancha zaxira kerak? Xavfsizlik zaxirasi 30 dona bo‘lsa, ROP qancha?",
     ["100 dona va ROP 130 dona", "100 dona va ROP 100 dona", "130 dona va ROP 160 dona", "150 dona va ROP 180 dona"], 0,
     "Lead time talabi = 20×5=100. ROP = 100+30=130 dona."),
    ("Yetkazib beruvchi X narx bo‘yicha 5% arzon, ammo oxirgi 20 buyurtmaning 6 tasini kechiktirgan. Y narxi qimmatroq, lekin 20 buyurtmaning 19 tasini vaqtida yetkazgan. Ishlab chiqarish to‘xtashi qimmatga tushadigan korxona nimani birinchi tekshirishi kerak?",
     ["Faqat birlik narxini solishtirish",
      "Kechikishning ishlab chiqarishga ta’siri va umumiy xarajatni hisoblash",
      "X ni avtomatik tanlash, chunki arzon",
      "Y ni avtomatik tanlash, chunki doim vaqtida"], 1,
     "Tanlov total cost va kechikish oqibatiga bog‘liq. Narxdagi tejamkorlik ishlab chiqarish to‘xtashi xarajatidan kichik bo‘lishi mumkin."),
    ("Omborda 500 dona mahsulot bor, oyiga 50 dona sotiladi. Yetkazib beruvchi minimal 600 dona buyurtma talab qilmoqda. Talab o‘zgarmasa, yangi buyurtma kelgach taxminan necha oylik zaxira bo‘ladi?",
     ["10 oy", "12 oy", "22 oy", "11 oy"], 2,
     "Jami 500+600=1 100 dona. 1 100÷50=22 oylik zaxira. Bu ortiqcha zaxira va pulning omborda muzlab qolish xavfini ko‘rsatadi."),
    ("Kompaniyada buyurtmalarning 96%i to‘liq bajariladi, lekin faqat 70%i va’da qilingan kunda yetib boradi. Muammo ko‘proq qaysi yo‘nalishda?",
     ["Mahsulot yetishmasligi", "Yetkazish rejalashtiruvi va transport muddatlari", "Mahsulot sifati", "Ombor inventarizatsiyasi"], 1,
     "To‘liqlik yuqori, vaqtida yetkazish past. Demak asosiy muammo zaxira miqdoridan ko‘ra muddat va transport rejasida bo‘lishi ehtimol."),
    ("Savdo prognozi 1 000 dona edi, haqiqiy talab 1 300 dona bo‘ldi. Ombor 1 100 dona jo‘natdi. Qaysi tahlil eng to‘g‘ri?",
     ["Prognoz xatosi 30%, qondirilmagan talab 200 dona",
      "Prognoz xatosi 20%, qondirilmagan talab 300 dona",
      "Prognoz aniq, chunki 1 000 dona rejalashtirilgan",
      "Prognoz xatosi 10%, qondirilmagan talab 200 dona"], 0,
     "Prognoz xatosi = (1 300−1 000)/1 000 = 30%. Qondirilmagan talab = 1 300−1 100 = 200 dona."),
]
ROLES = [
    ("Xarid menejeri", "Buyurtma va xarid rejasidagi kechikish haqida dalil keltiring."),
    ("Ombor menejeri", "Zaxira, qayta buyurtma nuqtasi va stockout xavfini izohlang."),
    ("Yetkazib beruvchi", "Jo‘natma muddati, aloqa va kechikish haqida ogohlantirishni izohlang."),
    ("Transport menejeri", "Marshrut, tirbandlik va yetkazish rejasini tahlil qiling."),
    ("Mijoz", "Xizmat darajasi, kelishilgan muddat va bekor qilingan buyurtma oqibatini tushuntiring."),
    ("Bosh direktor", "Jarayonlararo muvofiqlashtirish va KPIlar asosida qaror chiqaring."),
]
VERDICTS = [
    ("Avval tezkor transport bilan qolgan mahsulotni yuborish, keyin sabablarni alohida ko‘rib chiqish", "a"),
    ("Mijozga qisman yetkazish rejasini taklif qilish, buyurtma–ta’minot–transport zanjirini birgalikda tekshirish va aniq javobgar hamda muddatli tuzatish rejasini belgilash", "b"),
    ("Kelajakda bunday holat bo‘lmasligi uchun barcha mahsulotlar zaxirasini bir xil miqdorda oshirish", "c"),
]
SCM_TERMS = (
    "zaxira", "buyurtma", "talab", "yetkaz", "lead time", "rop", "xarid",
    "ombor", "transport", "marshrut", "kpi", "safety stock", "mijoz",
    "ta'minot", "ta’minot", "reja", "prognoz", "supplier", "yetkazib beruvchi",
)

def _student(chat_id, user, get_students):
    students = get_students() or {}
    return students.get(str(chat_id)) or students.get(str(getattr(user, "id", "")))

def _results(load_json):
    data = load_json(RESULTS_FILE, {})
    return data if isinstance(data, dict) else {}

def _save_result(load_json, save_json, student, user, game, score, maximum, details):
    teacher_code = str(student.get("teacher_code") or "")
    if not teacher_code:
        raise ValueError("Talaba akkaunti ustozga bog‘lanmagan.")
    rid = uuid.uuid4().hex[:12]
    record = {
        "id": rid,
        "game": game,
        "score": int(score),
        "maximum": int(maximum),
        "student_id": str(getattr(user, "id", "")),
        "student_chat_id": int(getattr(user, "id", 0)),
        "student_name": str(student.get("name") or getattr(user, "full_name", "Talaba"))[:120],
        "teacher_code": teacher_code,
        "details": details,
        "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "timestamp": time.time(),
    }
    data = _results(load_json)
    data[rid] = record
    # Keep the storage bounded without deleting recent submissions.
    if len(data) > 2000:
        data = dict(sorted(data.items(), key=lambda item: float(item[1].get("timestamp", 0)))[-1500:])
    save_json(RESULTS_FILE, data)
    try:
        if _SESSION_RECORDER:
            threading.Thread(target=_SESSION_RECORDER, args=(record,), daemon=True).start()
    except Exception:
        # Arena natijasi alohida saqlangan; dars sessiyasiga yozish best-effort.
        pass
    return record

def _student_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚖️ SCM Court", callback_data="arena:start:court")],
        [InlineKeyboardButton("🕵️ SCM Detective", callback_data="arena:start:detective")],
        [InlineKeyboardButton("🏆 SCM Millionaire", callback_data="arena:start:millionaire")],
    ])

async def open_student(message, context, get_students):
    user = message.from_user
    student = _student(message.chat_id, user, get_students)
    if not student or not student.get("teacher_code"):
        await message.reply_text("Avval ustoz kodingiz orqali ro‘yxatdan o‘ting. So‘ng SCM Arena ochiladi.")
        return
    context.user_data.pop("_scm_arena", None)
    await message.reply_text(
        "🎮 SCM ARENA\n\nUchta o‘yindan birini tanlang. Natijalar avtomatik hisoblanib, ustozingizga yuboriladi.",
        reply_markup=_student_keyboard(),
    )

async def open_teacher(message, teacher_code, get_students, load_json):
    if not teacher_code:
        await message.reply_text("Ustoz profili aniqlanmadi. Avval Ustoz roliga kiring.")
        return
    students = get_students() or {}
    mine = {str(uid): s for uid, s in students.items()
            if str(s.get("teacher_code") or "") == str(teacher_code)}
    records = _results(load_json)
    grouped = {}
    for rec in records.values():
        if str(rec.get("teacher_code") or "") != str(teacher_code):
            continue
        sid = str(rec.get("student_id") or "")
        game = str(rec.get("game") or "")
        old = grouped.setdefault(sid, {}).get(game)
        if old is None or float(rec.get("timestamp", 0)) > float(old.get("timestamp", 0)):
            grouped[sid][game] = rec
    rows = []
    lines = ["📊 SCM ARENA — GURUH NATIJALARI", ""]
    if not mine:
        await message.reply_text("Guruhingizda hali o‘quvchi yo‘q.")
        return
    for uid, student in mine.items():
        latest = grouped.get(uid, {})
        if not latest:
            lines.append(f"• {student.get('name', 'O‘quvchi')} — hali o‘ynamagan")
            continue
        earned = sum(int(x.get("score", 0)) for x in latest.values())
        possible = 100
        lines.append(f"• {student.get('name', 'O‘quvchi')}: {earned}/{possible} ball ({len(latest)}/3 o‘yin)")
        rows.append([InlineKeyboardButton(
            f"👤 {str(student.get('name') or 'O‘quvchi')[:28]} · {earned}/{possible}",
            callback_data=f"arena:teacher:student:{uid}"
        )])
    lines.extend(["", "O‘quvchini tanlab, har bir o‘yindagi bali va yozma javoblarini ko‘ring."])
    await message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows) if rows else None)

def _court_prompt(role):
    hint = dict(ROLES).get(role, "")
    return (
        f"⚖️ Sizning rolingiz: {role}\n{hint}\n\n"
        "Kamida 25 belgida dalilingizni yozing. Masalan, qaysi jarayon xato ishlagani va qanday tuzatish kerakligini tushuntiring."
    )

async def _show_question(query, game, index):
    bank = DETECTIVE if game == "detective" else MILLIONAIRE
    q, options, _, _ = bank[index]
    prefix = "det" if game == "detective" else "mil"
    maxn = len(bank)
    buttons = [[InlineKeyboardButton(f"{'ABCD'[i]}. {opt}", callback_data=f"arena:{prefix}:answer:{index}:{i}")]
               for i, opt in enumerate(options)]
    await query.message.reply_text(
        f"{'🕵️ DETECTIVE' if game == 'detective' else '🏆 MILLIONAIRE'} · {index + 1}/{maxn}\n\n{q}",
        reply_markup=InlineKeyboardMarkup(buttons),
    )

def _student_record_for_teacher(records, student_id, teacher_code):
    mine = [r for r in records.values()
            if str(r.get("student_id")) == str(student_id)
            and str(r.get("teacher_code")) == str(teacher_code)]
    latest = {}
    for rec in mine:
        g = rec.get("game")
        if g not in latest or float(rec.get("timestamp", 0)) > float(latest[g].get("timestamp", 0)):
            latest[g] = rec
    return latest

async def callback(update, context, get_students, get_teacher_code_by_chat_id, get_teachers, load_json):
    query = update.callback_query
    if not query or not query.data or not query.data.startswith("arena:"):
        return
    await query.answer()
    parts = query.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    user = query.from_user
    chat_id = query.message.chat_id if query.message else user.id

    if action == "start" and len(parts) >= 3:
        student = _student(chat_id, user, get_students)
        if not student or not student.get("teacher_code"):
            await query.message.reply_text("SCM Arena uchun avval ustoz kodingiz bilan ro‘yxatdan o‘ting.")
            return
        game = parts[2]
        context.user_data["_scm_arena"] = {"game": game, "started": time.time()}
        if game == "court":
            buttons = [[InlineKeyboardButton(f"👤 {role}", callback_data=f"arena:court:role:{i}")]
                       for i, (role, _) in enumerate(ROLES)]
            await query.message.reply_text(
                "⚖️ SCM COURT — KIM AYBDOR?\n\n"
                "Baraka Market 500 dona ichimlikni 5 kun ichida so‘radi. Omborda 80 dona bor, "
                "kunlik o‘rtacha talab 60 dona. Xarid bo‘limi buyurtmani 2 kun kech tasdiqladi; "
                "yetkazib beruvchi tayyorlashga 3 kun sarfladi, transport esa tirbandlik sabab yana 1 kun kechikdi. "
                "Mijoz 200 donani zudlik bilan, qolganini keyinroq olishga tayyor, ammo to‘liq buyurtma kechiksa jarima bor.\\n\\n"
                "O‘zingizning rolingizni tanlang:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
        elif game in ("detective", "millionaire"):
            context.user_data["_scm_arena"] = {"game": game, "index": 0, "correct": 0, "answers": [], "started": time.time()}
            await _show_question(query, game, 0)
        else:
            await query.message.reply_text("O‘yin topilmadi.")
        return

    state = context.user_data.get("_scm_arena") or {}
    game = state.get("game")
    if action == "court" and len(parts) >= 4 and parts[2] == "role":
        idx = int(parts[3])
        if not 0 <= idx < len(ROLES):
            return
        role = ROLES[idx][0]
        state.update(role=role, step="argument")
        context.user_data["_scm_arena"] = state
        await query.message.reply_text(_court_prompt(role))
        return

    if action == "court" and len(parts) >= 3 and parts[2] == "verdict":
        if game != "court" or state.get("step") != "verdict":
            await query.message.reply_text("Sud sessiyasi topilmadi. O‘yinni qayta boshlang.")
            return
        verdict = parts[3] if len(parts) > 3 else ""
        good = verdict == "b"
        argument = str(state.get("argument") or "")
        term_hits = sum(1 for term in SCM_TERMS if term in argument.lower())
        length_points = 5 if len(argument) >= 150 else 4 if len(argument) >= 100 else 3 if len(argument) >= 60 else 2
        concept_points = min(5, term_hits)
        score = (15 if good else 0) + length_points + concept_points + 5
        details = {
            "role": state.get("role", ""),
            "argument": argument[:2500],
            "verdict": verdict,
            "verdict_text": dict((v, k) for k, v in VERDICTS).get(verdict, "Tanlanmagan"),
            "rubric": {"qaror": 15 if good else 0, "dalil": length_points, "SCM tushunchalari": concept_points, "rol": 5},
        }
        student = _student(chat_id, user, get_students)
        if not student:
            await query.message.reply_text("Talaba profili topilmadi.")
            return
        rec = _save_result(load_json, _SAVE_JSON, student, user, "court", score, 30, details)
        context.user_data.pop("_scm_arena", None)
        await _notify_and_reply(query.message, context, student, rec, get_teachers)
        return

    if action in ("det", "mil") and len(parts) >= 5 and parts[2] == "answer":
        expected_game = "detective" if action == "det" else "millionaire"
        if game != expected_game:
            await query.message.reply_text("O‘yin sessiyasi topilmadi. Qayta boshlang.")
            return
        idx, choice = int(parts[3]), int(parts[4])
        bank = DETECTIVE if action == "det" else MILLIONAIRE
        if idx != int(state.get("index", -1)) or not 0 <= idx < len(bank) or state.get("answered"):
            await query.message.reply_text("Bu savol allaqachon javoblangan yoki eskirgan.")
            return
        correct = choice == bank[idx][2]
        state["correct"] = int(state.get("correct", 0)) + int(correct)
        state.setdefault("answers", []).append({"question": idx + 1, "choice": choice, "correct": correct})
        state["answered"] = True
        context.user_data["_scm_arena"] = state
        explain = ("✅ To‘g‘ri. " if correct else "❌ Noto‘g‘ri. ") + bank[idx][3]
        if idx + 1 < len(bank):
            await query.message.reply_text(explain, reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("Keyingi savol ➜", callback_data=f"arena:{action}:next:{idx + 1}")
            ]]))
        else:
            score = int(state["correct"]) * (6 if action == "det" else 4)
            details = {"correct": state["correct"], "total": len(bank), "answers": state["answers"]}
            student = _student(chat_id, user, get_students)
            rec = _save_result(load_json, _SAVE_JSON, student, user, expected_game, score, 30 if action == "det" else 40, details)
            context.user_data.pop("_scm_arena", None)
            await _notify_and_reply(query.message, context, student, rec, get_teachers)
        return

    if action in ("det", "mil") and len(parts) >= 4 and parts[2] == "next":
        if game != ("detective" if action == "det" else "millionaire"):
            return
        idx = int(parts[3])
        if not state.get("answered") or idx != int(state.get("index", -1)) + 1:
            await query.message.reply_text("Savol tartibi noto‘g‘ri. Joriy o‘yinni qayta oching.")
            return
        state.update(index=idx, answered=False)
        context.user_data["_scm_arena"] = state
        await _show_question(query, game, idx)
        return

    if action == "teacher" and len(parts) >= 4 and parts[2] == "student":
        teacher_code = get_teacher_code_by_chat_id(chat_id)
        student_id = str(parts[3])
        student = (get_students() or {}).get(student_id)
        if not teacher_code or not student or str(student.get("teacher_code")) != str(teacher_code):
            await query.message.reply_text("Bu o‘quvchi sizning guruhingizga tegishli emas.")
            return
        latest = _student_record_for_teacher(_results(load_json), student_id, teacher_code)
        lines = [f"📊 {student.get('name', 'O‘quvchi')} — SCM ARENA", ""]
        for key, label in (("court", "SCM Court"), ("detective", "SCM Detective"), ("millionaire", "SCM Millionaire")):
            rec = latest.get(key)
            if not rec:
                lines.append(f"• {label}: bajarilmagan")
                continue
            lines.append(f"• {label}: {rec.get('score', 0)}/{rec.get('maximum', 0)}")
            d = rec.get("details") or {}
            if key == "court":
                lines.extend([
                    f"  Rol: {d.get('role', '—')}",
                    f"  Qaror: {d.get('verdict_text', '—')}",
                    f"  Dalil: {d.get('argument', '—')[:1800]}",
                    f"  Rubrika: {d.get('rubric', {})}",
                ])
            else:
                lines.append(f"  To‘g‘ri javob: {d.get('correct', 0)}/{d.get('total', 0)}")
            lines.append(f"  Sana: {rec.get('submitted_at', '—')}")
        total = sum(int(r.get("score", 0)) for r in latest.values())
        maximum = 100
        lines.extend(["", f"🏆 Jami: {total}/{maximum} ball"])
        await query.message.reply_text("\n".join(lines))
        return

async def _notify_and_reply(message, context, student, record, get_teachers):
    game_labels = {"court": "SCM Court", "detective": "SCM Detective", "millionaire": "SCM Millionaire"}
    score = record["score"]
    maximum = record["maximum"]
    await message.reply_text(
        f"✅ {game_labels.get(record['game'], 'SCM Arena')} yakunlandi!\n"
        f"🏆 Natija: {score}/{maximum} ball\n"
        "Natijangiz ustozingizga yuborildi."
    )
    teacher = (get_teachers() or {}).get(str(record["teacher_code"])) or {}
    teacher_chat = teacher.get("chat_id")
    if teacher_chat:
        d = record.get("details") or {}
        report = (
            f"🎮 SCM ARENA — YANGI NATIJA\n\n"
            f"👤 O‘quvchi: {record['student_name']}\n"
            f"🎯 O‘yin: {game_labels.get(record['game'], record['game'])}\n"
            f"🏆 Ball: {score}/{maximum}\n"
            f"🕒 {record['submitted_at']}\n"
        )
        if record["game"] == "court":
            report += (
                f"\n👤 Rol: {d.get('role', '—')}\n"
                f"⚖️ Qaror: {d.get('verdict_text', '—')}\n"
                f"📝 Dalil:\n{d.get('argument', '—')[:2500]}\n"
                f"📋 Rubrika: {d.get('rubric', {})}"
            )
        else:
            report += f"\nTo‘g‘ri javoblar: {d.get('correct', 0)}/{d.get('total', 0)}"
        try:
            await context.bot.send_message(chat_id=int(teacher_chat), text=report)
        except Exception:
            # The persisted report remains available from the teacher menu.
            pass

async def handle_text(update, context, get_students):
    state = context.user_data.get("_scm_arena") or {}
    if state.get("game") != "court" or state.get("step") != "argument":
        return False
    msg = update.effective_message
    user = update.effective_user
    student = _student(update.effective_chat.id, user, get_students)
    if not student or not student.get("teacher_code"):
        context.user_data.pop("_scm_arena", None)
        await msg.reply_text("Talaba va ustoz bog‘lanishi topilmadi. O‘yinni qayta boshlang.")
        return True
    argument = (msg.text or "").strip()
    if len(argument) < 25:
        await msg.reply_text("Dalilingiz juda qisqa. Kamida 25 belgi bilan batafsilroq yozing.")
        return True
    state.update(step="verdict", argument=argument[:2500])
    context.user_data["_scm_arena"] = state
    buttons = [[InlineKeyboardButton(label, callback_data=f"arena:court:verdict:{code}")]
               for label, code in VERDICTS]
    await msg.reply_text("Endi sud qarorini tanlang:", reply_markup=InlineKeyboardMarkup(buttons))
    return True

def _SAVE_JSON(*args, **kwargs):
    raise RuntimeError("SCM Arena storage adapter not configured")

_SESSION_RECORDER = None

def configure_save_json(save_json):
    global _SAVE_JSON
    _SAVE_JSON = save_json

def configure_session_recorder(recorder):
    global _SESSION_RECORDER
    _SESSION_RECORDER = recorder
