"""Hasharchi Telegram bot mantiqi (OTP tasdiqlash, tadbir jadvali, soatlar)."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from typing import Any

import httpx

from app.config import settings
from app.database import db_session, init_db
from app.patterns import dispatch_outbox
from app.services import link_telegram_by_phone, list_public_events


MAIN_KEYBOARD = {
    "keyboard": [
        [{"text": "📱 Telefon raqamini ulash", "request_contact": True}],
        [{"text": "📅 Tadbirlarim"}, {"text": "⏱ Ishlagan soatlarim"}],
        [{"text": "🌐 Ochiq tadbirlar"}],
    ],
    "resize_keyboard": True,
}


def handle_telegram_update(conn: sqlite3.Connection, update: dict[str, Any]) -> dict[str, Any]:
    """Telegram Update obyektini qayta ishlaydi."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = (msg.get("text") or "").strip()
    contact = msg.get("contact")

    if not chat_id:
        return {"chat_id": "", "reply": "Xato: chat_id topilmadi.", "keyboard": MAIN_KEYBOARD}

    if contact and contact.get("phone_number"):
        raw_phone = str(contact["phone_number"])
        tg_username = str((msg.get("from") or {}).get("username") or "").strip().lstrip("@")
        try:
            linked = link_telegram_by_phone(conn, raw_phone, chat_id, telegram_username=tg_username)
        except ValueError as exc:
            return {"chat_id": chat_id, "reply": f"Raqam formati noto'g'ri: {exc}", "keyboard": MAIN_KEYBOARD}
        if not linked:
            return {
                "chat_id": chat_id,
                "reply": f"Raqamingiz ({raw_phone}) hali ro'yxatdan o'tmagan. Avval saytda ro'yxatdan o'ting.",
                "keyboard": MAIN_KEYBOARD,
            }
        reply = f"Salom, {linked['full_name']}! Telegram hisobingiz {linked['phone']} raqamiga ulandi."
        if linked.get("pending_otp"):
            reply += f"\n\nTasdiqlash kodingiz (OTP): {linked['pending_otp']}"
        return {"chat_id": chat_id, "reply": reply, "keyboard": MAIN_KEYBOARD}

    if text.startswith("/start"):
        return {
            "chat_id": chat_id,
            "reply": (
                "Assalomu alaykum! «Hasharchi» ko'ngillilar botiga xush kelibsiz.\n"
                "Raqamingizni tasdiqlash va tadbir xabarlarini olish uchun «📱 Telefon raqamini ulash» tugmasini bosing."
            ),
            "keyboard": MAIN_KEYBOARD,
        }

    if text in ("/events", "🌐 Ochiq tadbirlar"):
        events = list_public_events(conn)[:6]
        if not events:
            return {"chat_id": chat_id, "reply": "Hozircha ochiq tadbirlar yo'q.", "keyboard": MAIN_KEYBOARD}
        lines = ["Ochiq tadbirlar:"]
        for ev in events:
            lines.append(f"• {ev['title']} ({ev['city']}, {ev['start_date']} – {ev['end_date']})")
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": MAIN_KEYBOARD}

    user = conn.execute("SELECT * FROM users WHERE telegram_chat_id = ?", (chat_id,)).fetchone()
    if not user:
        return {
            "chat_id": chat_id,
            "reply": "Shaxsiy ma'lumotlar uchun avval «📱 Telefon raqamini ulash» tugmasini bosing.",
            "keyboard": MAIN_KEYBOARD,
        }

    if text in ("/my", "📅 Tadbirlarim"):
        rows = conn.execute(
            """
            SELECT e.title, e.start_date, e.end_date, e.address, COALESCE(d.name, 'Tayinlanmagan') AS dept_name, en.assigned_role
            FROM enrollments en
            JOIN events e ON e.id = en.event_id
            LEFT JOIN departments d ON d.id = en.department_id
            WHERE en.user_id = ?
            ORDER BY e.start_date ASC
            """,
            (user["id"],),
        ).fetchall()
        if not rows:
            return {"chat_id": chat_id, "reply": "Siz hali birorta tadbirga biriktirilmagansiz.", "keyboard": MAIN_KEYBOARD}
        lines = [f"{user['full_name']} — tadbir va bo'limlaringiz:"]
        for r in rows:
            lines.append(
                f"• {r['title']}\n  📅 {r['start_date']} – {r['end_date']}\n  📍 {r['address']}\n  Bo'lim: {r['dept_name']} | Rol: {r['assigned_role']}"
            )
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": MAIN_KEYBOARD}

    if text in ("/hours", "⏱ Ishlagan soatlarim"):
        row = conn.execute(
            "SELECT COALESCE(SUM(worked_hours), 0) AS total_hours, COUNT(DISTINCT event_id) AS evt_cnt FROM attendance_records WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
        return {
            "chat_id": chat_id,
            "reply": f"{user['full_name']}:\n• Qatnashgan tadbirlar: {row['evt_cnt']} ta\n• Jami soat: {round(row['total_hours'], 2)} soat",
            "keyboard": MAIN_KEYBOARD,
        }

    return {"chat_id": chat_id, "reply": "Buyruqlar: /start, /events, /my, /hours", "keyboard": MAIN_KEYBOARD}


def run_polling(stop_event: threading.Event | None = None) -> None:
    """Haqiqiy TELEGRAM_BOT_TOKEN bilan Telegram Bot API long-polling ishga tushiradi."""
    token = os.getenv("TELEGRAM_BOT_TOKEN") or settings.telegram_bot_token
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN muhit o'zgaruvchisi ko'rsatilmagan.")
    init_db()
    offset = 0
    base_url = f"https://api.telegram.org/bot{token}"
    print(f"[Hasharchi Bot] Polling ishga tushdi (@{settings.telegram_bot_username})", flush=True)
    while not (stop_event and stop_event.is_set()):
        try:
            resp = httpx.get(f"{base_url}/getUpdates", params={"timeout": 15, "offset": offset}, timeout=20.0)
            data = resp.json()
            if not data.get("ok"):
                print("[Hasharchi Bot] getUpdates xatosi:", data, flush=True)
                time.sleep(3)
                continue
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                with db_session() as conn:
                    res = handle_telegram_update(conn, upd)
                    dispatch_outbox(conn)
                if res.get("chat_id"):
                    chat_target = int(res["chat_id"]) if str(res["chat_id"]).lstrip("-").isdigit() else res["chat_id"]
                    sresp = httpx.post(
                        f"{base_url}/sendMessage",
                        json={"chat_id": chat_target, "text": res["reply"], "reply_markup": res["keyboard"]},
                        timeout=10.0,
                    )
                    if sresp.status_code != 200:
                        print("[Hasharchi Bot] sendMessage xatosi:", sresp.status_code, sresp.text, flush=True)
        except Exception as exc:
            if stop_event and stop_event.is_set():
                break
            print("[Hasharchi Bot] Polling xatosi:", exc, flush=True)
            time.sleep(3)


def start_polling_in_background() -> threading.Event | None:
    """FastAPI serveri bilan birga Telegram botni fon oqimida (thread) ishga tushiradi."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return None
    token = os.getenv("TELEGRAM_BOT_TOKEN") or settings.telegram_bot_token
    if not token:
        return None
    stop_event = threading.Event()
    t = threading.Thread(target=run_polling, args=(stop_event,), daemon=True, name="hasharchi-tg-bot")
    t.start()
    return stop_event


if __name__ == "__main__":
    run_polling()
