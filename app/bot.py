"""Hasharchi Telegram bot mantiqi (webhook va long-polling qo'llab-quvvatlashi bilan)."""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Any

import httpx

from app.config import settings
from app.database import db_session, init_db
from app.patterns import dispatch_outbox
from app.services import link_telegram_by_phone, list_events, list_news, list_plans


MAIN_KEYBOARD = {
    "keyboard": [
        [{"text": "📱 Telefon raqamini ulash", "request_contact": True}],
        [{"text": "📅 Yaqin tadbirlar"}, {"text": "🕒 Mening smenalarim"}],
        [{"text": "⏱ Ishlagan soatlarim"}, {"text": "📰 Yangiliklar"}],
        [{"text": "📋 Planlar"}],
    ],
    "resize_keyboard": True,
}


def handle_telegram_update(conn: sqlite3.Connection, update: dict[str, Any]) -> dict[str, Any]:
    """Telegram Update obyektini qayta ishlaydi va javob xabari hamda klaviaturani qaytaradi."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = (msg.get("text") or "").strip()
    contact = msg.get("contact")

    if not chat_id:
        return {"chat_id": "", "reply": "Xato: chat_id topilmadi.", "keyboard": MAIN_KEYBOARD}

    if contact and contact.get("phone_number"):
        raw_phone = str(contact["phone_number"])
        try:
            linked = link_telegram_by_phone(conn, raw_phone, chat_id)
        except ValueError as exc:
            return {"chat_id": chat_id, "reply": f"Raqam formati xato: {exc}", "keyboard": MAIN_KEYBOARD}
        if not linked:
            return {
                "chat_id": chat_id,
                "reply": (
                    f"Raqamingiz ({raw_phone}) tizimda hali ro'yxatdan o'tmagan.\n"
                    "Avval saytda ro'yxatdan o'ting, so'ngra raqamni tasdiqlash kodi shu botga keladi."
                ),
                "keyboard": MAIN_KEYBOARD,
            }
        reply = f"Salom, {linked['full_name']}! Telegram hisobingiz {linked['phone']} raqamiga muvaffaqiyatli ulandi."
        if linked.get("pending_otp"):
            reply += f"\n\nTasdiqlash kodingiz (OTP): {linked['pending_otp']}"
        return {"chat_id": chat_id, "reply": reply, "keyboard": MAIN_KEYBOARD}

    if text.startswith("/start"):
        return {
            "chat_id": chat_id,
            "reply": (
                "Assalomu alaykum! «Hasharchi» ko'ngillilar botiga xush kelibsiz.\n"
                "Raqamingizni tasdiqlash va smena eslatmalarini olish uchun "
                "«📱 Telefon raqamini ulash» tugmasini bosing."
            ),
            "keyboard": MAIN_KEYBOARD,
        }

    if text in ("/events", "📅 Yaqin tadbirlar"):
        events = list_events(conn)[:5]
        if not events:
            return {"chat_id": chat_id, "reply": "Hozircha faol tadbirlar yo'q.", "keyboard": MAIN_KEYBOARD}
        lines = ["Yaqin hasharlar va tadbirlar:"]
        for ev in events:
            lines.append(f"• {ev['title']}\n  📍 {ev['district']} | 📅 {ev['event_date']} | Bo'sh joy: {ev['free_slots']}/{ev['total_capacity']}")
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": MAIN_KEYBOARD}

    if text in ("/news", "📰 Yangiliklar"):
        items = list_news(conn)[:4]
        if not items:
            return {"chat_id": chat_id, "reply": "Hozircha yangiliklar yo'q.", "keyboard": MAIN_KEYBOARD}
        lines = ["So'nggi yangiliklar:"]
        for item in items:
            lines.append(f"• [{item['category']}] {item['title']}\n  {item['summary']}")
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": MAIN_KEYBOARD}

    if text in ("/plans", "📋 Planlar"):
        plans = list_plans(conn)[:4]
        if not plans:
            return {"chat_id": chat_id, "reply": "Hozircha rejalar kiritilmagan.", "keyboard": MAIN_KEYBOARD}
        lines = ["Tadbirlar va tayyorgarlik planlari:"]
        for p in plans:
            done = sum(1 for c in p["checklist"] if c.get("done"))
            total = len(p["checklist"])
            lines.append(f"• {p['title']} ({p['plan_date']}, {p['district']}) — {done}/{total} vazifa bajarildi")
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": MAIN_KEYBOARD}

    user = conn.execute("SELECT * FROM users WHERE telegram_chat_id = ?", (chat_id,)).fetchone()
    if not user:
        return {
            "chat_id": chat_id,
            "reply": "Shaxsiy smenalar va soatlarni ko'rish uchun avval «📱 Telefon raqamini ulash» tugmasini bosing.",
            "keyboard": MAIN_KEYBOARD,
        }

    if text in ("/my", "🕒 Mening smenalarim"):
        apps = conn.execute(
            """
            SELECT a.status, a.qr_token, e.title, e.event_date, e.address, s.start_time, s.end_time, r.name AS role_name
            FROM applications a
            JOIN events e ON e.id = a.event_id
            JOIN shifts s ON s.id = a.shift_id
            JOIN roles r ON r.id = a.role_id
            WHERE a.user_id = ? AND a.status IN ('pending', 'approved', 'waitlist')
            ORDER BY e.event_date ASC
            """,
            (user["id"],),
        ).fetchall()
        if not apps:
            return {"chat_id": chat_id, "reply": "Sizda faol arizalar yo'q. /events orqali tadbir tanlang.", "keyboard": MAIN_KEYBOARD}
        lines = [f"{user['full_name']} — kelish jadvalingiz:"]
        for a in apps:
            qr_info = f" | QR: {a['qr_token']}" if a["qr_token"] else ""
            lines.append(
                f"• {a['title']}\n  📅 {a['event_date']} ⏰ {a['start_time']}–{a['end_time']}\n"
                f"  📍 {a['address']}\n  Rol: {a['role_name']} | Holat: {a['status']}{qr_info}"
            )
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": MAIN_KEYBOARD}

    if text in ("/hours", "⏱ Ishlagan soatlarim"):
        row = conn.execute(
            """
            SELECT COALESCE(SUM(worked_hours), 0) AS total_hours,
                   COUNT(CASE WHEN worked_hours > 0 THEN 1 END) AS attended_count
            FROM applications WHERE user_id = ?
            """,
            (user["id"],),
        ).fetchone()
        return {
            "chat_id": chat_id,
            "reply": (
                f"{user['full_name']}:\n"
                f"• Qatnashgan tadbirlar: {row['attended_count']} ta\n"
                f"• Jami ishlagan vaqtingiz: {round(row['total_hours'], 2)} soat"
            ),
            "keyboard": MAIN_KEYBOARD,
        }

    return {
        "chat_id": chat_id,
        "reply": "Buyruqlar: /start, /events, /my, /hours, /news, /plans",
        "keyboard": MAIN_KEYBOARD,
    }


def run_polling() -> None:
    """Haqiqiy TELEGRAM_BOT_TOKEN berilganda Telegram Bot API orqali long-polling ishga tushiradi."""
    token = os.getenv("TELEGRAM_BOT_TOKEN") or settings.telegram_bot_token
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN muhit o'zgaruvchisi ko'rsatilmagan.")
    init_db()
    offset = 0
    base_url = f"https://api.telegram.org/bot{token}"
    while True:
        try:
            resp = httpx.get(f"{base_url}/getUpdates", params={"timeout": 25, "offset": offset}, timeout=30.0)
            data = resp.json()
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                with db_session() as conn:
                    res = handle_telegram_update(conn, upd)
                    dispatch_outbox(conn)
                if res.get("chat_id"):
                    httpx.post(
                        f"{base_url}/sendMessage",
                        json={"chat_id": res["chat_id"], "text": res["reply"], "reply_markup": res["keyboard"]},
                        timeout=10.0,
                    )
        except Exception as exc:
            print("Polling xatosi:", exc)
            time.sleep(3)


if __name__ == "__main__":
    run_polling()
