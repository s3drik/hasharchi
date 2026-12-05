"""Hasharchi Telegram bot mantiqi: Admin, Tashkilotchi, Team Lead va Volontyor uchun alohida menyular."""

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
from app.security import today_date_iso
from app.services import (
    BusinessError,
    PermissionDeniedError,
    admin_review_event,
    admin_review_organizer,
    lead_tick_attendance,
    link_telegram_by_phone,
    list_public_events,
    send_event_message,
)


GUEST_KEYBOARD = {
    "keyboard": [
        [{"text": "📱 Telefon raqamini ulash", "request_contact": True}],
        [{"text": "🌐 Ochiq tadbirlar"}],
    ],
    "resize_keyboard": True,
}

MAIN_KEYBOARD = {
    "keyboard": [
        [{"text": "📅 Tadbirlarim"}, {"text": "⏱ Ishlagan soatlarim"}],
        [{"text": "🌐 Ochiq tadbirlar"}],
    ],
    "resize_keyboard": True,
}

LEAD_KEYBOARD = {
    "keyboard": [
        [{"text": "📌 Mening bo'limim"}, {"text": "✅ Bugungi davomat"}],
        [{"text": "📢 Bo'limga xabar"}, {"text": "📅 Tadbirlarim"}],
        [{"text": "⏱ Ishlagan soatlarim"}, {"text": "🌐 Ochiq tadbirlar"}],
    ],
    "resize_keyboard": True,
}

ORGANIZER_KEYBOARD = {
    "keyboard": [
        [{"text": "📋 Mening tadbirlarim"}, {"text": "👥 Bo'limlar va a'zolar"}],
        [{"text": "📊 Tadbir davomati"}, {"text": "📢 Xabar yuborish"}],
        [{"text": "🌐 Ochiq tadbirlar"}],
    ],
    "resize_keyboard": True,
}

ADMIN_KEYBOARD = {
    "keyboard": [
        [{"text": "📊 Statistika"}, {"text": "⏳ Kutilayotgan so'rovlar"}],
        [{"text": "🏢 Tashkilotchilar"}, {"text": "📅 Barcha tadbirlar"}],
        [{"text": "📬 Outbox & Audit"}, {"text": "🌐 Ochiq tadbirlar"}],
    ],
    "resize_keyboard": True,
}


def _is_team_lead(conn: sqlite3.Connection, user_id: int) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM departments d JOIN events e ON e.id = d.event_id
        WHERE d.lead_user_id = ? AND e.status = 'active' LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    return bool(row)


def _keyboard_for_user(conn: sqlite3.Connection, user: sqlite3.Row | dict[str, Any] | None) -> dict[str, Any]:
    if not user:
        return GUEST_KEYBOARD
    if user["role"] == "admin":
        return ADMIN_KEYBOARD
    if user["role"] == "organizer":
        return ORGANIZER_KEYBOARD
    if _is_team_lead(conn, user["id"]):
        return LEAD_KEYBOARD
    return MAIN_KEYBOARD


def _handle_admin_command(conn: sqlite3.Connection, admin_user: dict[str, Any], text: str) -> str | None:
    """Administratorga xos Telegram buyruqlari va tezkor moderatsiya amallari."""
    if text in ("/stats", "📊 Statistika"):
        vol_cnt = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'volunteer'").fetchone()[0]
        org_cnt = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'organizer'").fetchone()[0]
        adm_cnt = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
        blocked_cnt = conn.execute("SELECT COUNT(*) FROM users WHERE is_blocked = 1").fetchone()[0]
        pend_orgs = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'organizer' AND organizer_status = 'pending'").fetchone()[0]

        ev_pub = conn.execute("SELECT COUNT(*) FROM events WHERE approval_status = 'approved' AND is_public = 1").fetchone()[0]
        ev_priv = conn.execute("SELECT COUNT(*) FROM events WHERE approval_status = 'approved' AND is_public = 0").fetchone()[0]
        ev_pend = conn.execute("SELECT COUNT(*) FROM events WHERE approval_status = 'pending'").fetchone()[0]

        enr_cnt = conn.execute("SELECT COUNT(*) FROM enrollments").fetchone()[0]
        hours_sum = round(conn.execute("SELECT COALESCE(SUM(worked_hours), 0) FROM attendance_records").fetchone()[0], 2)
        cert_cnt = conn.execute("SELECT COUNT(*) FROM certificates").fetchone()[0]
        q_cnt = conn.execute("SELECT COUNT(*) FROM notification_outbox WHERE status = 'queued'").fetchone()[0]
        s_cnt = conn.execute("SELECT COUNT(*) FROM notification_outbox WHERE status = 'sent'").fetchone()[0]

        return (
            "📊 HASHARCHI ADMIN STATISTIKASI\n\n"
            f"👥 Foydalanuvchilar:\n"
            f"  • Volontyorlar: {vol_cnt}\n"
            f"  • Tashkilotchilar: {org_cnt} (kutilmoqda: {pend_orgs})\n"
            f"  • Adminlar: {adm_cnt} | Bloklangan: {blocked_cnt}\n\n"
            f"📅 Tadbirlar:\n"
            f"  • Tasdiqlangan ochiq: {ev_pub}\n"
            f"  • Tasdiqlangan yopiq: {ev_priv}\n"
            f"  • Tasdiqlash kutilmoqda: {ev_pend}\n\n"
            f"⚡ Faollik:\n"
            f"  • Tadbirga biriktirilganlar: {enr_cnt}\n"
            f"  • Jami ishlagan soat: {hours_sum} soat\n"
            f"  • Berilgan sertifikatlar: {cert_cnt}\n\n"
            f"📬 Telegram Outbox: yuborilgan={s_cnt}, navbatda={q_cnt}"
        )

    if text in ("/pending", "⏳ Kutilayotgan so'rovlar"):
        orgs = conn.execute(
            "SELECT id, company_name, full_name, phone FROM users WHERE role = 'organizer' AND organizer_status = 'pending' ORDER BY id DESC"
        ).fetchall()
        evs = conn.execute(
            """
            SELECT e.id, e.title, e.start_date, u.company_name
            FROM events e JOIN users u ON u.id = e.organizer_id
            WHERE e.approval_status = 'pending' ORDER BY e.id DESC
            """
        ).fetchall()
        if not orgs and not evs:
            return "✅ Hozircha tasdiqlash kutilayotgan tashkilotchi yoki tadbir yo'q."
        lines = ["⏳ KUTILAYOTGAN SO'ROVLAR:"]
        if orgs:
            lines.append("\n🏢 Tashkilotchilar:")
            for o in orgs:
                lines.append(
                    f"  • #{o['id']} {o['company_name']} ({o['full_name']}, {o['phone']})\n"
                    f"    Tasdiqlash: /approve_org_{o['id']} | Rad: /reject_org_{o['id']}"
                )
        if evs:
            lines.append("\n📅 Tadbirlar:")
            for e in evs:
                lines.append(
                    f"  • #{e['id']} {e['title']} ({e['company_name']}, {e['start_date']})\n"
                    f"    Tasdiqlash: /approve_event_{e['id']} | Rad: /reject_event_{e['id']}"
                )
        return "\n".join(lines)

    if text in ("/orgs", "🏢 Tashkilotchilar"):
        orgs = conn.execute("SELECT id, company_name, full_name, phone, organizer_status FROM users WHERE role = 'organizer' ORDER BY id DESC LIMIT 12").fetchall()
        if not orgs:
            return "Hozircha ro'yxatdan o'tgan tashkilotchilar yo'q."
        lines = ["🏢 TASHKILOTCHILAR RO'YXATI:"]
        for o in orgs:
            icon = "✅" if o["organizer_status"] == "approved" else ("⏳" if o["organizer_status"] == "pending" else "❌")
            lines.append(f"  {icon} #{o['id']} {o['company_name']} — {o['full_name']} ({o['phone']}) [{o['organizer_status']}]")
        return "\n".join(lines)

    if text in ("/all_events", "📅 Barcha tadbirlar"):
        evs = conn.execute(
            """
            SELECT e.id, e.title, e.city, e.start_date, e.approval_status, e.is_public, e.status,
                   (SELECT COUNT(*) FROM enrollments en WHERE en.event_id = e.id) AS cnt
            FROM events e ORDER BY e.id DESC LIMIT 12
            """
        ).fetchall()
        if not evs:
            return "Hozircha yaratilgan tadbirlar yo'q."
        lines = ["📅 BARCHA TADBIRLAR:"]
        for e in evs:
            vis = "Ochiq" if e["is_public"] else "Yopiq"
            lines.append(f"  • #{e['id']} {e['title']} ({e['city']}, {e['start_date']}) | {e['approval_status']} | {e['status']} | {vis} | {e['cnt']} kishi")
        return "\n".join(lines)

    if text in ("/audit", "📬 Outbox & Audit"):
        logs = conn.execute("SELECT action, details, created_at FROM audit_logs ORDER BY id DESC LIMIT 8").fetchall()
        out_rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM notification_outbox GROUP BY status").fetchall()
        summary = ", ".join(f"{r['status']}: {r['cnt']}" for r in out_rows) or "bo'sh"
        lines = [f"📬 Outbox holati: {summary}", "\n📝 Oxirgi audit yozuvlari:"]
        for l in logs:
            lines.append(f"  • [{l['created_at'][5:16]}] {l['action']}: {l['details'][:70]}")
        return "\n".join(lines)

    for prefix, kind, decision in [
        ("/approve_org_", "org", "approved"),
        ("/reject_org_", "org", "rejected"),
        ("/approve_event_", "event", "approved"),
        ("/reject_event_", "event", "rejected"),
    ]:
        if text.startswith(prefix):
            raw_id = text[len(prefix):].strip()
            if not raw_id.isdigit():
                return "ID raqami noto'g'ri."
            target_id = int(raw_id)
            try:
                if kind == "org":
                    admin_review_organizer(conn, admin_user, target_id, decision)
                    return f"✅ Tashkilotchi #{target_id} holati '{decision}' qilib yangilandi."
                admin_review_event(conn, admin_user, target_id, decision)
                return f"✅ Tadbir #{target_id} holati '{decision}' qilib yangilandi."
            except (BusinessError, PermissionDeniedError) as exc:
                return f"Xato: {exc}"

    return None


def _handle_organizer_command(conn: sqlite3.Connection, org_user: dict[str, Any], text: str) -> str | None:
    """Tadbir asoschisi (tashkilotchi) uchun Telegram menyusi va tezkor xabar yuborish."""
    if text in ("/org_events", "📋 Mening tadbirlarim"):
        evs = conn.execute(
            """
            SELECT e.id, e.title, e.start_date, e.end_date, e.approval_status, e.status, e.is_public, e.invite_code,
                   (SELECT COUNT(*) FROM enrollments en WHERE en.event_id = e.id) AS cnt,
                   (SELECT COUNT(*) FROM departments d WHERE d.event_id = e.id) AS dcnt
            FROM events e WHERE e.organizer_id = ? ORDER BY e.id DESC
            """,
            (org_user["id"],),
        ).fetchall()
        if not evs:
            return "Sizda hali yaratilgan tadbirlar yo'q. Saytda tashkilotchi kabinetidan tadbir yarating."
        lines = [f"📋 {org_user['company_name'] or org_user['full_name']} tadbirlari:"]
        for e in evs:
            vis = "Ochiq" if e["is_public"] else "Yopiq"
            lines.append(
                f"• #{e['id']} {e['title']}\n"
                f"  📅 {e['start_date']} – {e['end_date']} | {e['approval_status']} | {e['status']} | {vis}\n"
                f"  👥 {e['cnt']} volontyor | {e['dcnt']} bo'lim | Link kodi: /join/{e['invite_code']}"
            )
        return "\n".join(lines)

    if text in ("/org_depts", "👥 Bo'limlar va a'zolar"):
        evs = conn.execute("SELECT id, title FROM events WHERE organizer_id = ? AND status = 'active' ORDER BY id DESC", (org_user["id"],)).fetchall()
        if not evs:
            return "Faol tadbirlaringiz topilmadi."
        lines = ["👥 FAOL TADBIR BO'LIMLARI:"]
        for e in evs:
            depts = conn.execute(
                """
                SELECT d.id, d.name, d.capacity, u.full_name AS lead_name,
                       (SELECT COUNT(*) FROM enrollments en WHERE en.department_id = d.id) AS cnt
                FROM departments d LEFT JOIN users u ON u.id = d.lead_user_id
                WHERE d.event_id = ? ORDER BY d.id
                """,
                (e["id"],),
            ).fetchall()
            lines.append(f"\n📌 #{e['id']} {e['title']}:")
            if not depts:
                lines.append("  Hozircha bo'lim yaratilmagan.")
            for d in depts:
                lines.append(f"  • {d['name']} ({d['cnt']}/{d['capacity']}) — Lead: {d['lead_name'] or 'tayinlanmagan'}")
        return "\n".join(lines)

    if text in ("/org_attendance", "📊 Tadbir davomati"):
        today = today_date_iso()
        evs = conn.execute("SELECT id, title FROM events WHERE organizer_id = ? ORDER BY id DESC LIMIT 5", (org_user["id"],)).fetchall()
        if not evs:
            return "Tadbirlaringiz topilmadi."
        lines = [f"📊 BUGUNGI DAVOMAT ({today}):"]
        for e in evs:
            total = conn.execute("SELECT COUNT(*) FROM enrollments WHERE event_id = ?", (e["id"],)).fetchone()[0]
            checked_in = conn.execute(
                "SELECT COUNT(*) FROM attendance_records WHERE event_id = ? AND work_date = ? AND check_in_at != ''",
                (e["id"], today),
            ).fetchone()[0]
            checked_out = conn.execute(
                "SELECT COUNT(*) FROM attendance_records WHERE event_id = ? AND work_date = ? AND check_out_at != ''",
                (e["id"], today),
            ).fetchone()[0]
            hrs = round(
                conn.execute("SELECT COALESCE(SUM(worked_hours), 0) FROM attendance_records WHERE event_id = ?", (e["id"],)).fetchone()[0], 2
            )
            lines.append(f"• #{e['id']} {e['title']}\n  Keldi: {checked_in}/{total} | Ketdi: {checked_out} | Jami soat: {hrs}")
        return "\n".join(lines)

    if text in ("/broadcast", "📢 Xabar yuborish"):
        evs = conn.execute("SELECT id, title FROM events WHERE organizer_id = ? AND status = 'active' ORDER BY id DESC", (org_user["id"],)).fetchall()
        if not evs:
            return "Xabar yuborish uchun faol tadbir topilmadi."
        lines = ["📢 Tadbir volontyorlariga Telegram xabar yuborish uchun quyidagicha yozing:\n"]
        for e in evs:
            lines.append(f"  /send_{e['id']} Xabar matni   ({e['title']})")
        return "\n".join(lines)

    if text.startswith("/send_"):
        rest = text[len("/send_"):].strip()
        parts = rest.split(" ", 1)
        if len(parts) < 2 or not parts[0].isdigit() or not parts[1].strip():
            return "Format: /send_<tadbir_id> Xabar matni"
        eid = int(parts[0])
        try:
            res = send_event_message(conn, eid, org_user, parts[1].strip(), department_id=None)
            return f"✅ Xabar #{eid} tadbirning {res['recipient_count']} nafar volontyoriga yuborildi."
        except (BusinessError, PermissionDeniedError) as exc:
            return f"Xato: {exc}"

    return None


def _handle_lead_command(conn: sqlite3.Connection, lead_user: dict[str, Any], text: str) -> str | None:
    """Bo'lim ish boshqaruvchisi (Team Lead) uchun Telegram menyusi: bo'lim, davomat tick va xabar."""
    depts = conn.execute(
        """
        SELECT d.id, d.name, d.location, d.event_id, e.title AS event_title
        FROM departments d JOIN events e ON e.id = d.event_id
        WHERE d.lead_user_id = ? AND e.status = 'active'
        ORDER BY d.id
        """,
        (lead_user["id"],),
    ).fetchall()
    if not depts:
        return None

    if text in ("/my_dept", "📌 Mening bo'limim"):
        lines = ["📌 SIZ BOSHQARADIGAN BO'LIMLAR:"]
        for d in depts:
            members = conn.execute(
                """
                SELECT u.id, u.full_name, u.phone, u.telegram_username, en.assigned_role
                FROM enrollments en JOIN users u ON u.id = en.user_id
                WHERE en.department_id = ? ORDER BY u.full_name
                """,
                (d["id"],),
            ).fetchall()
            lines.append(f"\n🏢 {d['name']} ({d['event_title']})\n  📍 {d['location'] or '—'} | A'zolar: {len(members)}")
            for m in members:
                tg = f" @{m['telegram_username']}" if m["telegram_username"] else ""
                lines.append(f"  • {m['full_name']} ({m['assigned_role']}) — {m['phone']}{tg}")
        return "\n".join(lines)

    if text in ("/dept_attendance", "✅ Bugungi davomat"):
        today = today_date_iso()
        lines = [f"✅ BO'LIM DAVOMATI ({today}):"]
        for d in depts:
            lines.append(f"\n🏢 {d['name']} ({d['event_title']}):")
            members = conn.execute(
                """
                SELECT u.id, u.full_name, ar.check_in_at, ar.check_out_at, ar.worked_hours
                FROM enrollments en
                JOIN users u ON u.id = en.user_id
                LEFT JOIN attendance_records ar ON ar.event_id = en.event_id AND ar.user_id = en.user_id AND ar.work_date = ?
                WHERE en.department_id = ? ORDER BY u.full_name
                """,
                (today, d["id"]),
            ).fetchall()
            if not members:
                lines.append("  Bo'limda hali volontyor yo'q.")
            for m in members:
                st = (
                    f"Ketdi ({m['worked_hours']} soat)"
                    if m["check_out_at"]
                    else (f"Keldi ({m['check_in_at'][11:16]})" if m["check_in_at"] else "Kelmagan")
                )
                lines.append(
                    f"  • {m['full_name']}: {st}\n"
                    f"    Keldi: /in_{d['event_id']}_{m['id']} | Ketdi: /out_{d['event_id']}_{m['id']}"
                )
        return "\n".join(lines)

    if text in ("/dept_broadcast", "📢 Bo'limga xabar"):
        lines = ["📢 Bo'limingiz volontyorlariga xabar yuborish uchun yozing:\n"]
        for d in depts:
            lines.append(f"  /dept_send_{d['id']} Xabar matni   ({d['name']})")
        return "\n".join(lines)

    if text.startswith("/dept_send_"):
        rest = text[len("/dept_send_"):].strip()
        parts = rest.split(" ", 1)
        if len(parts) < 2 or not parts[0].isdigit() or not parts[1].strip():
            return "Format: /dept_send_<bolim_id> Xabar matni"
        did = int(parts[0])
        match = next((d for d in depts if d["id"] == did), None)
        if not match:
            return "Siz faqat o'zingiz boshqaradigan bo'limga xabar yubora olasiz."
        try:
            res = send_event_message(conn, match["event_id"], lead_user, parts[1].strip(), department_id=did)
            return f"✅ Xabar '{res['department_name']}' bo'limining {res['recipient_count']} a'zosiga yuborildi."
        except (BusinessError, PermissionDeniedError) as exc:
            return f"Xato: {exc}"

    for prefix, action in [("/in_", "check_in"), ("/out_", "check_out")]:
        if text.startswith(prefix):
            parts = text[len(prefix):].strip().split("_")
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                return f"Format: {prefix}<event_id>_<user_id>"
            eid, uid = int(parts[0]), int(parts[1])
            try:
                res = lead_tick_attendance(conn, eid, lead_user, uid, action)
                return f"✅ Davomat belgilandi ({action}, soat: {res['worked_hours']})."
            except (BusinessError, PermissionDeniedError) as exc:
                return f"Xato: {exc}"

    return None


def handle_telegram_update(conn: sqlite3.Connection, update: dict[str, Any]) -> dict[str, Any]:
    """Telegram Update obyektini qayta ishlaydi."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = (msg.get("text") or "").strip()
    contact = msg.get("contact")

    if not chat_id:
        return {"chat_id": "", "reply": "Xato: chat_id topilmadi.", "keyboard": MAIN_KEYBOARD}

    existing_user = conn.execute("SELECT * FROM users WHERE telegram_chat_id = ?", (chat_id,)).fetchone()
    if not existing_user:
        from_username = str((msg.get("from") or {}).get("username") or "").strip().lstrip("@")
        if from_username:
            by_uname = conn.execute(
                "SELECT * FROM users WHERE LOWER(telegram_username) = LOWER(?) AND telegram_username != ''",
                (from_username,),
            ).fetchone()
            if by_uname:
                conn.execute("UPDATE users SET telegram_chat_id = ? WHERE id = ?", (chat_id, by_uname["id"]))
                conn.execute(
                    "UPDATE notification_outbox SET telegram_chat_id = ? WHERE phone = ? AND telegram_chat_id = ''",
                    (chat_id, by_uname["phone"]),
                )
                existing_user = conn.execute("SELECT * FROM users WHERE id = ?", (by_uname["id"],)).fetchone()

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
        kb = _keyboard_for_user(conn, linked)
        if linked["role"] == "admin":
            reply = (
                f"👑 Salom, {linked['full_name']}! Administrator hisobingiz ({linked['phone']}) botga ulandi.\n"
                "Pastdagi Admin menyusidan statistika, kutilayotgan so'rovlar va auditni boshqaring."
            )
            return {"chat_id": chat_id, "reply": reply, "keyboard": kb}
        if linked["role"] == "organizer":
            reply = f"🏢 Salom, {linked['full_name']}! Tashkilotchi hisobingiz ({linked['company_name'] or linked['phone']}) botga ulandi."
            if linked.get("pending_otp"):
                reply += f"\n\nTasdiqlash kodingiz (OTP): {linked['pending_otp']}"
            return {"chat_id": chat_id, "reply": reply, "keyboard": kb}
        reply = f"Salom, {linked['full_name']}! Telegram hisobingiz {linked['phone']} raqamiga ulandi."
        if linked.get("pending_otp"):
            reply += f"\n\nTasdiqlash kodingiz (OTP): {linked['pending_otp']}"
        return {"chat_id": chat_id, "reply": reply, "keyboard": kb}

    kb = _keyboard_for_user(conn, existing_user)

    if text.startswith("/start"):
        if existing_user and existing_user["role"] == "admin":
            return {
                "chat_id": chat_id,
                "reply": (
                    f"👑 Hasharchi Admin Bot ({existing_user['full_name']}).\n"
                    "Buyruqlar: /stats, /pending, /orgs, /all_events, /audit, /events"
                ),
                "keyboard": kb,
            }
        if existing_user and existing_user["role"] == "organizer":
            return {
                "chat_id": chat_id,
                "reply": (
                    f"🏢 Hasharchi Tashkilotchi Boti ({existing_user['company_name'] or existing_user['full_name']}).\n"
                    "Buyruqlar: /org_events, /org_depts, /org_attendance, /broadcast, /events"
                ),
                "keyboard": kb,
            }
        if existing_user and _is_team_lead(conn, existing_user["id"]):
            return {
                "chat_id": chat_id,
                "reply": (
                    f"📌 Hasharchi Team Lead Boti ({existing_user['full_name']}).\n"
                    "Buyruqlar: /my_dept, /dept_attendance, /dept_broadcast, /my, /hours, /events"
                ),
                "keyboard": kb,
            }
        if existing_user:
            return {
                "chat_id": chat_id,
                "reply": (
                    f"Salom, {existing_user['full_name']}! Hisobingiz ({existing_user['phone']}) ulangan.\n"
                    "Buyruqlar: /my (tadbirlarim), /hours (ishlagan soatlarim), /events (ochiq tadbirlar)"
                ),
                "keyboard": kb,
            }
        return {
            "chat_id": chat_id,
            "reply": (
                "Assalomu alaykum! «Hasharchi» ko'ngillilar botiga xush kelibsiz.\n"
                "Raqamingizni tasdiqlash va tadbir xabarlarini olish uchun «📱 Telefon raqamini ulash» tugmasini bosing."
            ),
            "keyboard": GUEST_KEYBOARD,
        }

    if existing_user and existing_user["role"] == "admin":
        admin_reply = _handle_admin_command(conn, dict(existing_user), text)
        if admin_reply is not None:
            return {"chat_id": chat_id, "reply": admin_reply, "keyboard": ADMIN_KEYBOARD}

    if existing_user and existing_user["role"] == "organizer":
        org_reply = _handle_organizer_command(conn, dict(existing_user), text)
        if org_reply is not None:
            return {"chat_id": chat_id, "reply": org_reply, "keyboard": ORGANIZER_KEYBOARD}

    if existing_user and existing_user["role"] == "volunteer":
        lead_reply = _handle_lead_command(conn, dict(existing_user), text)
        if lead_reply is not None:
            return {"chat_id": chat_id, "reply": lead_reply, "keyboard": LEAD_KEYBOARD}

    if text in ("/events", "🌐 Ochiq tadbirlar"):
        events = list_public_events(conn)[:6]
        if not events:
            return {"chat_id": chat_id, "reply": "Hozircha ochiq tadbirlar yo'q.", "keyboard": kb}
        lines = ["Ochiq tadbirlar:"]
        for ev in events:
            lines.append(f"• {ev['title']} ({ev['city']}, {ev['start_date']} – {ev['end_date']})")
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": kb}

    if not existing_user:
        return {
            "chat_id": chat_id,
            "reply": "Shaxsiy ma'lumotlar uchun avval «📱 Telefon raqamini ulash» tugmasini bosing.",
            "keyboard": GUEST_KEYBOARD,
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
            (existing_user["id"],),
        ).fetchall()
        if not rows:
            return {"chat_id": chat_id, "reply": "Siz hali birorta tadbirga biriktirilmagansiz.", "keyboard": kb}
        lines = [f"{existing_user['full_name']} — tadbir va bo'limlaringiz:"]
        for r in rows:
            lines.append(
                f"• {r['title']}\n  📅 {r['start_date']} – {r['end_date']}\n  📍 {r['address']}\n  Bo'lim: {r['dept_name']} | Rol: {r['assigned_role']}"
            )
        return {"chat_id": chat_id, "reply": "\n".join(lines), "keyboard": kb}

    if text in ("/hours", "⏱ Ishlagan soatlarim"):
        row = conn.execute(
            "SELECT COALESCE(SUM(worked_hours), 0) AS total_hours, COUNT(DISTINCT event_id) AS evt_cnt FROM attendance_records WHERE user_id = ?",
            (existing_user["id"],),
        ).fetchone()
        return {
            "chat_id": chat_id,
            "reply": f"{existing_user['full_name']}:\n• Qatnashgan tadbirlar: {row['evt_cnt']} ta\n• Jami soat: {round(row['total_hours'], 2)} soat",
            "keyboard": kb,
        }

    if existing_user["role"] == "admin":
        return {"chat_id": chat_id, "reply": "Admin buyruqlari: /stats, /pending, /orgs, /all_events, /audit", "keyboard": kb}
    if existing_user["role"] == "organizer":
        return {"chat_id": chat_id, "reply": "Tashkilotchi buyruqlari: /org_events, /org_depts, /org_attendance, /broadcast", "keyboard": kb}
    return {"chat_id": chat_id, "reply": "Buyruqlar: /start, /events, /my, /hours", "keyboard": kb}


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
