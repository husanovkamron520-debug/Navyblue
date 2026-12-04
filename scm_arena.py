"""SCM Arena — Telegram-native interactive games and teacher reports.

Scores are calculated on the server and persisted through bot.py's storage adapter.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

RESULTS_FILE = "scm_arena_results.json"
BTN_ARENA = "🎮 SCM Arena"
BTN_ARENA_RESULTS = "📊 SCM Arena natijalari"

DETECTIVE = [
    ("Zaxira 120 dona, kunlik talab 40 dona. Zaxira necha kunga yetadi?",
     ["2 kun", "3 kun", "4 kun", "5 kun"], 1,
     "120 ÷ 40 = 3 kun."),
    ("Kunlik talab 40 dona, yetkazib berish muddati 4 kun. Faqat lead time talabini qoplash uchun qancha kerak?",
     ["40 dona", "80 dona", "120 dona", "160 dona"], 3,
     "40 × 4 = 160 dona. Xavfsizlik zaxirasi bundan tashqari."),
    ("Qayta buyurtma nuqtasi 50 dona. Qachon buyurtma berish kerak?",
     ["Zaxira 200 bo‘lganda", "Zaxira 50 ga yetganda yoki pastlaganda", "Har kuni", "Oy oxirida"], 1,
     "ROP — qayta buyurtma nuqtasi."),
    ("Hisobotdagi eng katta rejalashtirish xatosi qaysi?",
     ["Kunlik talab va lead time'ni birga hisoblamaslik", "Do‘kon nomini yozish", "Zaxirani sanash", "Mahsulot turini ko‘rsatish"], 0,
     "Zaxira talab va yetkazib berish muddati bilan birga baholanadi."),
    ("Xavfsizlik zaxirasi nima uchun kerak?",
     ["Omborni to‘ldirish uchun", "Talab yoki yetkazib berishdagi noaniqlikdan himoyalanish uchun", "Narxni oshirish uchun", "Transportni almashtirish uchun"], 1,
     "Safety stock noaniqlik va kutilmagan kechikishlar xavfini kamaytiradi."),
]

MILLIONAIRE = [
    ("Supply Chain Management nimani boshqaradi?",
     ["Faqat omborni", "Mahsulot, axborot va pul oqimlarining manbadan mijozgacha harakatini", "Faqat reklamani", "Faqat ish vaqtini"], 1,
     "SCM ta’minot zanjiridagi oqimlarni muvofiqlashtiradi."),
    ("EOQ modeli nimani aniqlashga yordam beradi?",
     ["Optimal buyurtma miqdorini", "Xodimlar sonini", "Mahsulot dizaynini", "Transport rangini"], 0,
     "EOQ buyurtma va saqlash xarajatlari muvozanatidagi miqdorni topadi."),
    ("FIFO nimani anglatadi?",
     ["Oxirgi kirgan birinchi chiqadi", "Birinchi kirgan birinchi chiqadi", "Eng qimmat mahsulot chiqadi", "Tasodifiy chiqarish"], 1,
     "FIFO — First In, First Out."),
    ("Lead time nima?",
     ["Sotuv narxi", "Buyurtmadan mahsulot kelguncha o‘tadigan vaqt", "Ombor maydoni", "Yillik foyda"], 1,
     "Lead time — buyurtma va yetkazib berish oralig‘idagi vaqt."),
    ("KPI nimaga xizmat qiladi?",
     ["Natijani o‘lchash va baholashga", "Qadoqlashga", "Ishga qabul qilishga", "Omborni bezashga"], 0,
     "KPI — asosiy samaradorlik ko‘rsatkichi."),
    ("Stockout deganda nima tushuniladi?",
     ["Ortiqcha zaxira", "Mahsulot zaxirasi tugab qolishi", "Yangi ombor", "Narx pasayishi"], 1,
     "Stockout — talabni mavjud zaxira bilan qondira olmaslik."),
    ("ABC tahlilida A toifadagi mahsulotlar odatda qanday?",
     ["Qiymat jihatidan eng muhim mahsulotlar", "Eng arzon mahsulotlar", "Faqat buziladigan mahsulotlar", "Talabi yo‘q mahsulotlar"], 0,
     "ABC mahsulotlarni qiymati yoki ahamiyatiga qarab guruhlaydi."),
    ("Yetkazib beruvchi tanlashda qaysi omillar muhim?",
     ["Faqat eng past narx", "Narx, sifat, ishonchlilik va yetkazish muddati", "Faqat logotip", "Faqat ofis manzili"], 1,
     "Eng arzon variant doim eng yaxshi variant emas."),
    ("Xavfsizlik zaxirasi qaysi xavfni kamaytiradi?",
     ["Talab va yetkazishdagi noaniqlikni", "Soliq stavkasini", "Reklama xarajatini", "Mahsulot rangini"], 0,
     "Safety stock kutilmagan talab yoki kechikishlarga qarshi buferdir."),
    ("OTIF nimani o‘lchaydi?",
     ["Buyurtmalar vaqtida va to‘liq yetkazilganini", "Ombor haroratini", "Davomatni", "Tannarxni"], 0,
     "OTIF — On Time In Full."),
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
    ("Faqat kechikkan xodimni jazolash", "a"),
    ("Jarayonlarni birgalikda tahlil qilib, javobgarlik va tuzatish rejasini belgilash", "b"),
    ("Mijozga chegirma berib, ichki jarayonlarni o‘zgartirmaslik", "c"),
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
        possible = sum(int(x.get("maximum", 0)) for x in latest.values())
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
                "Baraka Market 500 dona ichimlik buyurtma qildi. Omborda 80 dona bor edi. "
                "Xarid tasdiqlanishi kechikdi, yetkazib beruvchi jo‘natmani kechiktirdi, "
                "transport menejeri tirbandlikni oldindan hisobga olmadi. Mijoz buyurtmaning bir qismini bekor qildi.\n\n"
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
        rec = _save_result(load_json, __import__("builtins").getattr(context.application, "scm_arena_save_json", None) or _SAVE_JSON, student, user, "court", score, 30, details)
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
        maximum = sum(int(r.get("maximum", 0)) for r in latest.values())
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

def configure_save_json(save_json):
    global _SAVE_JSON
    _SAVE_JSON = save_json
