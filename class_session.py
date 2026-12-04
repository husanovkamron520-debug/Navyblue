"""Two-hour classroom sessions shared by SC14 and Telegram SCM Arena."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

CLASSROOM_ID = (os.environ.get("SC14_CLASSROOM_GROUP_324_ID") or
                "1e48685e-9378-46db-b75c-b2cd99a28663").strip()
BTN_SESSION_START = "▶️ 2 soatlik darsni boshlash"
BTN_SESSION_REPORT = "📊 Dars natijalari"
BTN_SESSION_MY_RESULT = "🏆 Dars reytingi"


def _rpc(db_request, name, payload):
    if not CLASSROOM_ID:
        raise RuntimeError("SC14 guruh ID sozlanmagan")
    return db_request("POST", f"rpc/{name}", payload)


def _date(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone(timedelta(hours=5))).strftime("%H:%M")
    except Exception:
        return str(value or "—")


def _score(value):
    return "—" if value is None else f"{float(value):.2f}".rstrip("0").rstrip(".")


async def start_session(message, db_request):
    try:
        result = _rpc(db_request, "start_class_session", {
            "p_classroom_id": CLASSROOM_ID,
            "p_telegram_user_id": int(message.chat_id),
        })
        await message.reply_text(
            "✅ 2 soatlik dars sessiyasi boshlandi!\n\n"
            f"⏱ Boshlanishi: {_date(result.get('started_at'))}\n"
            f"🏁 Tugashi: {_date(result.get('ends_at'))}\n\n"
            "SC14 keys baholari va SCM Arena o‘yinlari shu sessiyaga yig‘iladi. "
            "Yakunlanmagan yoki baholanmagan ishlar o‘rtachaga kiritilmaydi."
        )
    except Exception as exc:
        logger.exception("Could not start Group 324 class session")
        await message.reply_text(
            "⚠️ Dars sessiyasini ochib bo‘lmadi. O‘qituvchi akkaunti Group 324 bilan "
            "bog‘langanini tekshiring.\n"
            f"Sabab: {str(exc)[:240]}"
        )


async def show_report(message, db_request):
    try:
        result = _rpc(db_request, "get_class_session_report", {
            "p_telegram_user_id": int(message.chat_id),
            "p_session_id": None,
        })
        if not result or not result.get("found"):
            await message.reply_text("Hali Group 324 uchun dars sessiyasi topilmadi.")
            return
        session = result.get("session") or {}
        students = result.get("students") or []
        teacher = bool(result.get("is_teacher"))
        lines = [
            "📊 2 SOATLIK DARS — GROUP 324",
            f"Holat: {'Yakunlangan' if session.get('status') == 'completed' else 'Faol'}",
            f"Boshlanish: {_date(session.get('started_at'))} UZT",
            f"Tugash: {_date(session.get('ends_at'))} UZT",
            "",
            "🏆 UMUMIY REYTING (90 ballik tizim)",
        ]
        detail_lines = []
        for index, student in enumerate(students, 1):
            score = student.get("score_90")
            score_text = f"{_score(score)}/90" if score is not None else "Hali natija yo‘q"
            lines.append(
                f"{index}. {student.get('name') or 'Talaba'} — {score_text} "
                f"· {int(student.get('activity_count') or 0)} faoliyat"
            )
            if teacher or student.get("is_me"):
                detail_lines.append(f"👤 {student.get('name') or 'Talaba'}")
                if not (student.get("activities") or []):
                    detail_lines.append("   Hali baholangan faoliyat yo‘q")
                for activity in student.get("activities") or []:
                    detail_lines.append(
                        f"   • {activity.get('title')}: "
                        f"{_score(activity.get('score'))}/{_score(activity.get('maximum'))}"
                    )
                    for game in (activity.get("games") or []):
                        detail_lines.append(
                            f"      - {game.get('title')}: "
                            f"{_score(game.get('score'))}/{_score(game.get('maximum'))}"
                        )
        lines.extend([
            "",
            "Hisoblash: har bir SC14 keys alohida faoliyat; SCM Arena uch o‘yini "
            "bitta umumiy faoliyat. Faoliyatlar foizi o‘rtachasi × 0.9 = 90 ball.",
        ])
        await message.reply_text("\\n".join(lines))
        if detail_lines:
            chunk = []
            size = 0
            for line in detail_lines:
                if size + len(line) + 1 > 3500 and chunk:
                    await message.reply_text("\\n".join(chunk))
                    chunk, size = [], 0
                chunk.append(line)
                size += len(line) + 1
            if chunk:
                await message.reply_text("\\n".join(chunk))
    except Exception as exc:
        logger.exception("Could not load Group 324 class report")
        await message.reply_text(f"⚠️ Dars natijalarini olishda xato: {str(exc)[:240]}")


def record_arena_game(db_request, record):
    """Best-effort bridge: Arena's own result is already persisted independently."""
    try:
        return _rpc(db_request, "record_class_session_arena_game", {
            "p_classroom_id": CLASSROOM_ID,
            "p_telegram_user_id": int(record.get("student_chat_id") or record.get("student_id")),
            "p_game": str(record.get("game") or ""),
            "p_score": float(record.get("score") or 0),
            "p_maximum": float(record.get("maximum") or 0),
            "p_student_name": str(record.get("student_name") or ""),
            "p_details": record.get("details") or {},
        })
    except Exception:
        logger.exception("SCM Arena result could not be added to the active class session")
        return None
