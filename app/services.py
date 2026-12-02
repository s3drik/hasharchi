"""Hasharchi biznes mantiq qatlami (Service Layer)."""

from __future__ import annotations

import io
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import qrcode

from app.config import settings
from app.patterns import (
    AuditLogObserver,
    EventBus,
    ExporterFactory,
    ImporterFactory,
    OutboxNotificationObserver,
    dispatch_outbox,
)
from app.security import (
    add_minutes_iso,
    generate_otp_code,
    hash_password,
    normalize_phone,
    sign_qr_payload,
    utc_now_iso,
    verify_password,
    verify_qr_payload,
)


def create_event_bus() -> EventBus:
    """Standart kuzatuvchilar bilan EventBus yaratadi."""
    bus = EventBus()
    bus.subscribe(OutboxNotificationObserver())
    bus.subscribe(AuditLogObserver())
    return bus


event_bus = create_event_bus()


class BusinessError(ValueError):
    """Biznes qoidasi buzilganda ko'tariladigan xato."""


class PermissionDeniedError(PermissionError):
    """Huquq yetarli bo'lmaganda ko'tariladigan xato."""


# =============================================================================
# AUTH & TELEGRAM OTP
# =============================================================================

def register_user(
    conn: sqlite3.Connection,
    full_name: str,
    raw_phone: str,
    password: str,
    role: str = "volunteer",
    district: str = "Chilonzor",
    skills: str = "",
) -> dict[str, Any]:
    """Yangi foydalanuvchi yaratadi va Telegram/SMS tasdiqlash kodini navbatga qo'yadi."""
    name = (full_name or "").strip()
    if len(name) < 2:
        raise BusinessError("Ism familiya kamida 2 ta belgidan iborat bo'lishi kerak.")
    if role not in ("volunteer", "organizer"):
        raise BusinessError("Rol faqat 'volunteer' yoki 'organizer' bo'lishi mumkin.")

    phone = normalize_phone(raw_phone)
    existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
    if existing:
        raise BusinessError("Bu telefon raqami allaqachon ro'yxatdan o'tgan.")

    pw_hash = hash_password(password)
    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO users (full_name, phone, password_hash, role, district, skills,
                           is_verified, is_blocked, organizer_approved, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
        """,
        (name, phone, pw_hash, role, district.strip() or "Chilonzor", skills.strip(), 0 if role == "organizer" else 1, now),
    )
    user_id = cur.lastrowid
    otp = issue_otp(conn, phone, user_id=user_id, purpose="verify")
    return {"user_id": user_id, "phone": phone, "otp_code": otp}


def issue_otp(conn: sqlite3.Connection, raw_phone: str, user_id: int | None = None, purpose: str = "verify") -> str:
    """Yangi 6 xonali OTP kodi yaratib, Telegram bot orqali yuborish navbatiga qo'yadi."""
    phone = normalize_phone(raw_phone)
    user = conn.execute("SELECT id, telegram_chat_id FROM users WHERE phone = ?", (phone,)).fetchone()
    uid = user_id or (user["id"] if user else None)
    chat_id = user["telegram_chat_id"] if user else ""

    code = generate_otp_code()
    conn.execute("UPDATE otp_codes SET used = 1 WHERE phone = ? AND used = 0", (phone,))
    conn.execute(
        "INSERT INTO otp_codes (phone, code, purpose, expires_at, used, created_at) VALUES (?, ?, ?, ?, 0, ?)",
        (phone, code, purpose, add_minutes_iso(settings.otp_ttl_minutes), utc_now_iso()),
    )
    event_bus.notify(
        "otp_issued",
        {
            "user_id": uid,
            "phone": phone,
            "telegram_chat_id": chat_id,
            "message": f"Hasharchi tasdiqlash kodingiz: {code} (amal qilish muddati {settings.otp_ttl_minutes} daqiqa).",
            "audit_details": f"OTP yaratildi: {phone} ({purpose})",
        },
        conn,
    )
    dispatch_outbox(conn)
    return code


def verify_otp(conn: sqlite3.Connection, raw_phone: str, code: str) -> dict[str, Any]:
    """Telefon raqamini OTP kodi orqali tasdiqlaydi."""
    phone = normalize_phone(raw_phone)
    row = conn.execute(
        "SELECT * FROM otp_codes WHERE phone = ? AND used = 0 ORDER BY id DESC LIMIT 1",
        (phone,),
    ).fetchone()
    if not row:
        raise BusinessError("Faol tasdiqlash kodi topilmadi. Qaytadan kod so'rang.")
    if row["expires_at"] < utc_now_iso():
        raise BusinessError("Tasdiqlash kodi muddati tugagan.")
    if row["code"] != (code or "").strip():
        raise BusinessError("Tasdiqlash kodi noto'g'ri.")

    conn.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
    conn.execute("UPDATE users SET is_verified = 1 WHERE phone = ?", (phone,))
    user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    if not user:
        raise BusinessError("Foydalanuvchi topilmadi.")
    return dict(user)


def authenticate_user(conn: sqlite3.Connection, raw_phone: str, password: str) -> dict[str, Any]:
    """Foydalanuvchini telefon raqami va parol bilan tekshiradi (lockout himoyasi bilan)."""
    phone = normalize_phone(raw_phone)
    user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    if not user:
        raise BusinessError("Telefon raqami yoki parol noto'g'ri.")
    if user["is_blocked"]:
        raise PermissionDeniedError("Hisobingiz administrator tomonidan bloklangan.")

    now = utc_now_iso()
    if user["locked_until"] and user["locked_until"] > now:
        raise BusinessError("Ko'p xato urinish sababli hisob vaqtincha bloklangan. Keyinroq urinib ko'ring.")

    if not verify_password(password, user["password_hash"]):
        attempts = user["failed_attempts"] + 1
        locked_until = add_minutes_iso(settings.lockout_minutes) if attempts >= settings.max_login_attempts else ""
        conn.execute(
            "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
            (attempts, locked_until, user["id"]),
        )
        if locked_until:
            raise BusinessError(
                f"{settings.max_login_attempts} marta xato parol kiritildi. Hisob {settings.lockout_minutes} daqiqaga bloklandi."
            )
        raise BusinessError("Telefon raqami yoki parol noto'g'ri.")

    if not user["is_verified"]:
        raise BusinessError("Telefon raqamingiz hali tasdiqlanmagan. Telegram bot orqali kodni tasdiqlang.")

    conn.execute("UPDATE users SET failed_attempts = 0, locked_until = '' WHERE id = ?", (user["id"],))
    return dict(user)


def link_telegram_by_phone(conn: sqlite3.Connection, raw_phone: str, chat_id: str) -> dict[str, Any] | None:
    """Telegram botda kontakt yuborilganda chat_id ni foydalanuvchiga bog'laydi va faol OTP ni yuboradi."""
    phone = normalize_phone(raw_phone)
    user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    if not user:
        return None
    conn.execute("UPDATE users SET telegram_chat_id = ? WHERE id = ?", (str(chat_id), user["id"]))
    pending_otp = conn.execute(
        "SELECT code FROM otp_codes WHERE phone = ? AND used = 0 AND expires_at >= ? ORDER BY id DESC LIMIT 1",
        (phone, utc_now_iso()),
    ).fetchone()
    updated = dict(conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())
    updated["pending_otp"] = pending_otp["code"] if pending_otp else None
    return updated


# =============================================================================
# TADBIRLAR, SMENALAR VA ROLLAR
# =============================================================================

def list_events(
    conn: sqlite3.Connection,
    district: str = "",
    category: str = "",
    query: str = "",
    include_all: bool = False,
) -> list[dict[str, Any]]:
    """Tadbirlarni filtrlash va har bir tadbir bo'yicha smena/bo'sh joy ma'lumotlarini yig'ish."""
    sql = """
        SELECT e.*, u.full_name AS organizer_name
        FROM events e
        JOIN users u ON u.id = e.organizer_id
        WHERE 1=1
    """
    params: list[Any] = []
    if not include_all:
        sql += " AND e.status = 'active'"
    if district:
        sql += " AND LOWER(e.district) = LOWER(?)"
        params.append(district.strip())
    if category:
        sql += " AND LOWER(e.category) = LOWER(?)"
        params.append(category.strip())
    if query:
        sql += " AND (LOWER(e.title) LIKE LOWER(?) OR LOWER(e.description) LIKE LOWER(?) OR LOWER(e.address) LIKE LOWER(?))"
        like = f"%{query.strip()}%"
        params.extend([like, like, like])
    sql += " ORDER BY e.event_date ASC, e.id DESC"

    events = [dict(r) for r in conn.execute(sql, params).fetchall()]
    for ev in events:
        stats = conn.execute(
            """
            SELECT
                COALESCE(SUM(r.capacity), 0) AS total_capacity,
                (SELECT COUNT(*) FROM applications a
                 WHERE a.event_id = ? AND a.status IN ('approved', 'pending')) AS taken_slots,
                (SELECT COUNT(*) FROM applications a
                 WHERE a.event_id = ? AND a.status = 'waitlist') AS waitlist_count
            FROM roles r
            JOIN shifts s ON s.id = r.shift_id
            WHERE s.event_id = ?
            """,
            (ev["id"], ev["id"], ev["id"]),
        ).fetchone()
        ev["total_capacity"] = stats["total_capacity"]
        ev["taken_slots"] = stats["taken_slots"]
        ev["free_slots"] = max(0, stats["total_capacity"] - stats["taken_slots"])
        ev["waitlist_count"] = stats["waitlist_count"]
    return events


def get_event_detail(conn: sqlite3.Connection, event_id: int) -> dict[str, Any] | None:
    """Tadbirning to'liq tafsilotini, smenalari va rollari bilan qaytaradi."""
    ev_row = conn.execute(
        "SELECT e.*, u.full_name AS organizer_name, u.phone AS organizer_phone FROM events e JOIN users u ON u.id = e.organizer_id WHERE e.id = ?",
        (event_id,),
    ).fetchone()
    if not ev_row:
        return None
    ev = dict(ev_row)
    shifts = [dict(s) for s in conn.execute("SELECT * FROM shifts WHERE event_id = ? ORDER BY start_time ASC", (event_id,)).fetchall()]
    for sh in shifts:
        roles = [dict(r) for r in conn.execute("SELECT * FROM roles WHERE shift_id = ? ORDER BY id ASC", (sh["id"],)).fetchall()]
        for rl in roles:
            taken = conn.execute(
                "SELECT COUNT(*) FROM applications WHERE role_id = ? AND status IN ('approved', 'pending')",
                (rl["id"],),
            ).fetchone()[0]
            wait = conn.execute(
                "SELECT COUNT(*) FROM applications WHERE role_id = ? AND status = 'waitlist'",
                (rl["id"],),
            ).fetchone()[0]
            rl["taken"] = taken
            rl["free"] = max(0, rl["capacity"] - taken)
            rl["waitlist"] = wait
        sh["roles"] = roles
    ev["shifts"] = shifts
    return ev


def create_event(
    conn: sqlite3.Connection,
    organizer_id: int,
    title: str,
    category: str,
    district: str,
    address: str,
    event_date: str,
    description: str,
    required_gear: str = "",
    shift_title: str = "Asosiy smena",
    start_time: str = "09:00",
    end_time: str = "13:00",
    role_name: str = "Umumiy ko'ngilli",
    capacity: int = 15,
) -> int:
    """Yangi tadbir, smena va rol yaratadi."""
    if not title.strip() or not district.strip() or not address.strip() or not event_date.strip():
        raise BusinessError("Tadbir nomi, hudud, manzil va sana majburiy.")
    if start_time >= end_time:
        raise BusinessError("Smena tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
    if capacity < 1:
        raise BusinessError("Rol sig'imi kamida 1 bo'lishi kerak.")

    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO events (title, category, district, address, event_date, description, required_gear, organizer_id, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (title.strip(), category.strip() or "Umumiy", district.strip(), address.strip(), event_date.strip(),
         description.strip(), required_gear.strip(), organizer_id, now),
    )
    event_id = cur.lastrowid
    scur = conn.execute(
        "INSERT INTO shifts (event_id, title, start_time, end_time) VALUES (?, ?, ?, ?)",
        (event_id, shift_title.strip() or "Asosiy smena", start_time, end_time),
    )
    conn.execute(
        "INSERT INTO roles (shift_id, name, capacity) VALUES (?, ?, ?)",
        (scur.lastrowid, role_name.strip() or "Ko'ngilli", capacity),
    )
    event_bus.notify(
        "event_created",
        {"actor_id": organizer_id, "audit_details": f"Tadbir #{event_id}: {title}"},
        conn,
    )
    return event_id


def cancel_event(conn: sqlite3.Connection, event_id: int, actor: dict[str, Any]) -> None:
    """Tadbirni bekor qiladi (faqat o'z tashkilotchisi yoki admin) va barcha qatnashchilarni xabardor qiladi."""
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")
    if actor["role"] != "admin" and ev["organizer_id"] != actor["id"]:
        raise PermissionDeniedError("Siz faqat o'zingiz yaratgan tadbirni bekor qila olasiz.")

    conn.execute("UPDATE events SET status = 'cancelled' WHERE id = ?", (event_id,))
    affected = conn.execute(
        """
        SELECT a.user_id, u.phone, u.telegram_chat_id
        FROM applications a JOIN users u ON u.id = a.user_id
        WHERE a.event_id = ? AND a.status IN ('pending', 'approved', 'waitlist')
        """,
        (event_id,),
    ).fetchall()
    conn.execute(
        "UPDATE applications SET status = 'cancelled' WHERE event_id = ? AND status IN ('pending', 'approved', 'waitlist')",
        (event_id,),
    )
    for row in affected:
        event_bus.notify(
            "event_cancelled",
            {
                "actor_id": actor["id"],
                "user_id": row["user_id"],
                "phone": row["phone"],
                "telegram_chat_id": row["telegram_chat_id"],
                "message": f"Diqqat! '{ev['title']}' ({ev['event_date']}) tadbiri tashkilotchi tomonidan bekor qilindi.",
            },
            conn,
        )
    dispatch_outbox(conn)


# =============================================================================
# ARIZALAR, VAQT TO'QNASHUVI, KUTISH RO'YXATI VA QR DAVOMAT
# =============================================================================

def _times_overlap(s1: str, e1: str, s2: str, e2: str) -> bool:
    return s1 < e2 and s2 < e1


def apply_for_role(conn: sqlite3.Connection, user_id: int, role_id: int) -> dict[str, Any]:
    """Ko'ngillini rolga yozadi: takroriy ariza, vaqt to'qnashuvi va sig'imni tekshiradi."""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user or user["is_blocked"]:
        raise PermissionDeniedError("Faol foydalanuvchi topilmadi yoki hisob bloklangan.")

    role = conn.execute(
        """
        SELECT r.id AS role_id, r.name AS role_name, r.capacity,
               s.id AS shift_id, s.title AS shift_title, s.start_time, s.end_time,
               e.id AS event_id, e.title AS event_title, e.event_date, e.status AS event_status
        FROM roles r
        JOIN shifts s ON s.id = r.shift_id
        JOIN events e ON e.id = s.event_id
        WHERE r.id = ?
        """,
        (role_id,),
    ).fetchone()
    if not role:
        raise BusinessError("Tanlangan rol topilmadi.")
    if role["event_status"] != "active":
        raise BusinessError("Bu tadbir faol emas.")

    dup = conn.execute(
        """
        SELECT id FROM applications
        WHERE user_id = ? AND shift_id = ? AND status IN ('pending', 'approved', 'waitlist')
        """,
        (user_id, role["shift_id"]),
    ).fetchone()
    if dup:
        raise BusinessError("Siz ushbu smenaga allaqachon ariza topshirgansiz.")

    existing_same_day = conn.execute(
        """
        SELECT e.title, s.start_time, s.end_time
        FROM applications a
        JOIN shifts s ON s.id = a.shift_id
        JOIN events e ON e.id = a.event_id
        WHERE a.user_id = ? AND e.event_date = ? AND a.status IN ('pending', 'approved')
        """,
        (user_id, role["event_date"]),
    ).fetchall()
    for ex in existing_same_day:
        if _times_overlap(role["start_time"], role["end_time"], ex["start_time"], ex["end_time"]):
            raise BusinessError(
                f"Vaqt to'qnashuvi: siz '{ex['title']}' tadbirining {ex['start_time']}–{ex['end_time']} smenasiga yozilgansiz."
            )

    taken = conn.execute(
        "SELECT COUNT(*) FROM applications WHERE role_id = ? AND status IN ('approved', 'pending')",
        (role_id,),
    ).fetchone()[0]
    status = "waitlist" if taken >= role["capacity"] else "pending"

    cur = conn.execute(
        """
        INSERT INTO applications (user_id, event_id, shift_id, role_id, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, role["event_id"], role["shift_id"], role_id, status, utc_now_iso()),
    )
    app_id = cur.lastrowid

    msg = (
        f"Siz '{role['event_title']}' tadbiridagi '{role['role_name']}' roli uchun kutish ro'yxatiga qo'shildingiz."
        if status == "waitlist"
        else f"Arizangiz qabul qilindi: '{role['event_title']}' — {role['role_name']} ({role['event_date']} {role['start_time']})."
    )
    event_bus.notify(
        "application_created",
        {
            "user_id": user_id,
            "phone": user["phone"],
            "telegram_chat_id": user["telegram_chat_id"],
            "message": msg,
            "audit_details": f"Ariza #{app_id} holati={status}",
        },
        conn,
    )
    dispatch_outbox(conn)
    return {"id": app_id, "status": status}


def _promote_waitlist_if_available(conn: sqlite3.Connection, role_id: int) -> int | None:
    """Rolda joy bo'shaganda kutish ro'yxatidagi birinchi ko'ngillini navbatga ko'taradi."""
    role = conn.execute(
        """
        SELECT r.capacity, r.name AS role_name, e.title AS event_title
        FROM roles r JOIN shifts s ON s.id = r.shift_id JOIN events e ON e.id = s.event_id
        WHERE r.id = ?
        """,
        (role_id,),
    ).fetchone()
    if not role:
        return None
    taken = conn.execute(
        "SELECT COUNT(*) FROM applications WHERE role_id = ? AND status IN ('approved', 'pending')",
        (role_id,),
    ).fetchone()[0]
    if taken >= role["capacity"]:
        return None

    candidate = conn.execute(
        """
        SELECT a.id, a.user_id, u.phone, u.telegram_chat_id
        FROM applications a JOIN users u ON u.id = a.user_id
        WHERE a.role_id = ? AND a.status = 'waitlist'
        ORDER BY a.id ASC LIMIT 1
        """,
        (role_id,),
    ).fetchone()
    if not candidate:
        return None

    conn.execute("UPDATE applications SET status = 'pending' WHERE id = ?", (candidate["id"],))
    event_bus.notify(
        "waitlist_promoted",
        {
            "user_id": candidate["user_id"],
            "phone": candidate["phone"],
            "telegram_chat_id": candidate["telegram_chat_id"],
            "message": f"Xushxabar! '{role['event_title']}' tadbiridagi '{role['role_name']}' rolida joy bo'shadi va arizangiz ko'rib chiqishga ko'tarildi.",
        },
        conn,
    )
    return candidate["id"]


def review_application(
    conn: sqlite3.Connection,
    app_id: int,
    decision: str,
    actor: dict[str, Any],
    reason: str = "",
) -> dict[str, Any]:
    """Tashkilotchi arizani tasdiqlaydi (QR token beradi) yoki sabab bilan rad etadi."""
    if decision not in ("approved", "rejected"):
        raise BusinessError("Qaror faqat 'approved' yoki 'rejected' bo'lishi kerak.")
    app_row = conn.execute(
        """
        SELECT a.*, e.organizer_id, e.title AS event_title, e.event_date, s.start_time,
               u.phone, u.telegram_chat_id
        FROM applications a
        JOIN events e ON e.id = a.event_id
        JOIN shifts s ON s.id = a.shift_id
        JOIN users u ON u.id = a.user_id
        WHERE a.id = ?
        """,
        (app_id,),
    ).fetchone()
    if not app_row:
        raise BusinessError("Ariza topilmadi.")
    if actor["role"] != "admin" and app_row["organizer_id"] != actor["id"]:
        raise PermissionDeniedError("Siz faqat o'z tadbiringiz arizalarini boshqara olasiz.")

    if decision == "rejected":
        if not reason.strip():
            raise BusinessError("Rad etish uchun sabab ko'rsatilishi shart.")
        conn.execute(
            "UPDATE applications SET status = 'rejected', rejection_reason = ? WHERE id = ?",
            (reason.strip(), app_id),
        )
        _promote_waitlist_if_available(conn, app_row["role_id"])
        msg = f"'{app_row['event_title']}' tadbiriga arizangiz rad etildi. Sabab: {reason.strip()}"
        qr_token = ""
    else:
        qr_token = sign_qr_payload(app_id, app_row["user_id"], app_row["event_id"])
        conn.execute(
            "UPDATE applications SET status = 'approved', rejection_reason = '', qr_token = ? WHERE id = ?",
            (qr_token, app_id),
        )
        msg = (
            f"Tabriklaymiz! '{app_row['event_title']}' ({app_row['event_date']} {app_row['start_time']}) "
            f"tadbiriga arizangiz tasdiqlandi. QR chipta kodingiz: {qr_token}"
        )

    event_bus.notify(
        f"application_{decision}",
        {
            "actor_id": actor["id"],
            "user_id": app_row["user_id"],
            "phone": app_row["phone"],
            "telegram_chat_id": app_row["telegram_chat_id"],
            "message": msg,
        },
        conn,
    )
    dispatch_outbox(conn)
    return {"id": app_id, "status": decision, "qr_token": qr_token}


def cancel_application(conn: sqlite3.Connection, app_id: int, actor: dict[str, Any]) -> None:
    """Ko'ngilli o'z arizasini bekor qiladi (IDOR himoyasi + kutish ro'yxatini ko'tarish)."""
    app_row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    if not app_row:
        raise BusinessError("Ariza topilmadi.")
    if actor["role"] != "admin" and app_row["user_id"] != actor["id"]:
        raise PermissionDeniedError("Siz boshqa foydalanuvchining arizasini bekor qila olmaysiz.")
    if app_row["status"] == "cancelled":
        return
    conn.execute("UPDATE applications SET status = 'cancelled' WHERE id = ?", (app_id,))
    _promote_waitlist_if_available(conn, app_row["role_id"])
    dispatch_outbox(conn)


def generate_qr_png_bytes(qr_token: str) -> bytes:
    """QR-kod tokenidan PNG rasm baytlarini yaratadi."""
    img = qrcode.make(qr_token)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def scan_qr_attendance(
    conn: sqlite3.Connection,
    qr_code: str,
    action: str,
    actor: dict[str, Any],
    timestamp_iso: str | None = None,
) -> dict[str, Any]:
    """QR-kod orqali kelish (check_in) yoki ketish (check_out) vaqtini belgilaydi."""
    if action not in ("check_in", "check_out"):
        raise BusinessError("Amal 'check_in' yoki 'check_out' bo'lishi kerak.")
    parsed = verify_qr_payload(qr_code)
    if not parsed:
        raise BusinessError("QR-kod imzosi noto'g'ri yoki qalbaki.")
    app_id, user_id, event_id = parsed

    app_row = conn.execute(
        """
        SELECT a.*, e.organizer_id, e.title AS event_title, u.full_name, u.phone, u.telegram_chat_id
        FROM applications a
        JOIN events e ON e.id = a.event_id
        JOIN users u ON u.id = a.user_id
        WHERE a.id = ? AND a.user_id = ? AND a.event_id = ?
        """,
        (app_id, user_id, event_id),
    ).fetchone()
    if not app_row:
        raise BusinessError("QR-kodga mos ariza topilmadi.")
    if actor["role"] != "admin" and app_row["organizer_id"] != actor["id"]:
        raise PermissionDeniedError("Faqat tadbir tashkilotchisi yoki admin davomat belgilashi mumkin.")
    if app_row["status"] != "approved":
        raise BusinessError("Faqat tasdiqlangan arizalar uchun davomat belgilanadi.")

    ts = timestamp_iso or utc_now_iso()
    if action == "check_in":
        conn.execute("UPDATE applications SET check_in_at = ? WHERE id = ?", (ts, app_id))
        event_bus.notify(
            "qr_check_in",
            {
                "actor_id": actor["id"],
                "user_id": user_id,
                "phone": app_row["phone"],
                "telegram_chat_id": app_row["telegram_chat_id"],
                "message": f"Davomat: '{app_row['event_title']}' tadbiriga kelganingiz tasdiqlandi ({ts}).",
            },
            conn,
        )
        dispatch_outbox(conn)
        return {"application_id": app_id, "volunteer": app_row["full_name"], "check_in_at": ts, "worked_hours": app_row["worked_hours"]}

    if not app_row["check_in_at"]:
        raise BusinessError("Avval ko'ngillining kelishi (Check-in) belgilanishi kerak.")

    t_in = datetime.fromisoformat(app_row["check_in_at"])
    t_out = datetime.fromisoformat(ts)
    if t_out < t_in:
        raise BusinessError("Ketish vaqti kelish vaqtidan oldin bo'lishi mumkin emas.")
    hours = round((t_out - t_in).total_seconds() / 3600.0, 2)
    conn.execute("UPDATE applications SET check_out_at = ?, worked_hours = ? WHERE id = ?", (ts, hours, app_id))
    event_bus.notify(
        "qr_check_out",
        {
            "actor_id": actor["id"],
            "user_id": user_id,
            "phone": app_row["phone"],
            "telegram_chat_id": app_row["telegram_chat_id"],
            "message": f"Rahmat! '{app_row['event_title']}' tadbiridagi ishtirokingiz yakunlandi: {hours} soat hisoblandi.",
        },
        conn,
    )
    dispatch_outbox(conn)
    return {"application_id": app_id, "volunteer": app_row["full_name"], "check_out_at": ts, "worked_hours": hours}


# =============================================================================
# YANGILIKLAR, PLANLAR, HUJJATLAR VA IMPORT/EXPORT
# =============================================================================

def list_news(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT n.*, u.full_name AS author_name, e.title AS event_title
        FROM news n
        JOIN users u ON u.id = n.author_id
        LEFT JOIN events e ON e.id = n.event_id
        ORDER BY n.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def create_news(
    conn: sqlite3.Connection,
    author_id: int,
    title: str,
    summary: str,
    body: str,
    category: str = "Yangilik",
    event_id: int | None = None,
) -> int:
    if not title.strip() or not summary.strip():
        raise BusinessError("Yangilik sarlavhasi va qisqa mazmuni majburiy.")
    cur = conn.execute(
        "INSERT INTO news (title, summary, body, category, event_id, author_id, published_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (title.strip(), summary.strip(), body.strip() or summary.strip(), category.strip() or "Yangilik", event_id, author_id, utc_now_iso()),
    )
    news_id = cur.lastrowid
    volunteers = conn.execute("SELECT id, phone, telegram_chat_id FROM users WHERE role = 'volunteer' AND is_blocked = 0").fetchall()
    for v in volunteers:
        event_bus.notify(
            "news_published",
            {
                "actor_id": author_id,
                "user_id": v["id"],
                "phone": v["phone"],
                "telegram_chat_id": v["telegram_chat_id"],
                "message": f"Yangilik: {title.strip()} — {summary.strip()}",
            },
            conn,
        )
    dispatch_outbox(conn)
    return news_id


def list_plans(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT p.*, u.full_name AS owner_name, e.title AS event_title
        FROM plans p
        JOIN users u ON u.id = p.owner_id
        LEFT JOIN events e ON e.id = p.event_id
        ORDER BY p.plan_date ASC, p.id DESC
        """
    ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        try:
            item["checklist"] = json.loads(item["checklist_json"] or "[]")
        except json.JSONDecodeError:
            item["checklist"] = []
        result.append(item)
    return result


def create_plan(
    conn: sqlite3.Connection,
    owner_id: int,
    title: str,
    plan_date: str,
    district: str,
    target_volunteers: int,
    tasks_text: str,
    event_id: int | None = None,
) -> int:
    if not title.strip() or not plan_date.strip():
        raise BusinessError("Reja nomi va sanasi kiritilishi shart.")
    tasks = [{"task": line.strip(), "done": False} for line in (tasks_text or "").splitlines() if line.strip()]
    cur = conn.execute(
        """
        INSERT INTO plans (title, plan_date, district, target_volunteers, status, checklist_json, event_id, owner_id, created_at)
        VALUES (?, ?, ?, ?, 'planned', ?, ?, ?, ?)
        """,
        (title.strip(), plan_date.strip(), district.strip() or "Chilonzor", max(1, target_volunteers),
         json.dumps(tasks, ensure_ascii=False), event_id, owner_id, utc_now_iso()),
    )
    return cur.lastrowid


def toggle_plan_task(conn: sqlite3.Connection, plan_id: int, task_index: int) -> None:
    row = conn.execute("SELECT checklist_json FROM plans WHERE id = ?", (plan_id,)).fetchone()
    if not row:
        raise BusinessError("Reja topilmadi.")
    tasks = json.loads(row["checklist_json"] or "[]")
    if 0 <= task_index < len(tasks):
        tasks[task_index]["done"] = not bool(tasks[task_index].get("done"))
        done_count = sum(1 for t in tasks if t.get("done"))
        new_status = "done" if tasks and done_count == len(tasks) else ("in_progress" if done_count > 0 else "planned")
        conn.execute(
            "UPDATE plans SET checklist_json = ?, status = ? WHERE id = ?",
            (json.dumps(tasks, ensure_ascii=False), new_status, plan_id),
        )


def export_dataset(conn: sqlite3.Connection, dataset: str, fmt: str) -> tuple[bytes, str, str]:
    """Tanlangan jadvalni (events, attendance, volunteers) Factory Method orqali eksport qiladi."""
    exporter = ExporterFactory.create(fmt)
    if dataset == "events":
        title = "Tadbirlar jadvali"
        headers = ["ID", "Nomi", "Toifa", "Hudud", "Manzil", "Sana", "Holat", "Sig'im", "Band"]
        events = list_events(conn, include_all=True)
        rows = [[e["id"], e["title"], e["category"], e["district"], e["address"], e["event_date"], e["status"], e["total_capacity"], e["taken_slots"]] for e in events]
    elif dataset == "attendance":
        title = "Davomat va ishlangan soatlar hisoboti"
        headers = ["Ariza ID", "Ko'ngilli", "Telefon", "Tadbir", "Rol", "Holat", "Keldi", "Ketdi", "Soat"]
        recs = conn.execute(
            """
            SELECT a.id, u.full_name, u.phone, e.title, r.name AS role_name, a.status,
                   a.check_in_at, a.check_out_at, a.worked_hours
            FROM applications a
            JOIN users u ON u.id = a.user_id
            JOIN events e ON e.id = a.event_id
            JOIN roles r ON r.id = a.role_id
            ORDER BY a.id DESC
            """
        ).fetchall()
        rows = [[r["id"], r["full_name"], r["phone"], r["title"], r["role_name"], r["status"], r["check_in_at"], r["check_out_at"], r["worked_hours"]] for r in recs]
    elif dataset == "volunteers":
        title = "Ko'ngillilar ro'yxati"
        headers = ["ID", "Ism familiya", "Telefon", "Hudud", "Ko'nikmalar", "Tasdiqlangan", "Telegram ulangan"]
        users = conn.execute("SELECT id, full_name, phone, district, skills, is_verified, telegram_chat_id FROM users WHERE role = 'volunteer' ORDER BY id").fetchall()
        rows = [[u["id"], u["full_name"], u["phone"], u["district"], u["skills"], "Ha" if u["is_verified"] else "Yo'q", "Ha" if u["telegram_chat_id"] else "Yo'q"] for u in users]
    else:
        raise BusinessError(f"Noma'lum jadval: {dataset}")

    content = exporter.export(title, headers, rows)
    filename = f"hasharchi_{dataset}.{exporter.extension}"
    return content, exporter.content_type, filename


def import_dataset(
    conn: sqlite3.Connection,
    filename: str,
    raw_bytes: bytes,
    target: str,
    actor_id: int,
    doc_title: str = "",
) -> dict[str, Any]:
    """Excel (.xlsx), CSV yoki JSON fayldan tadbirlar yoki rejalarni import qiladi va hujjatni saqlaydi."""
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise BusinessError("Fayl hajmi 5 MB dan oshmasligi kerak.")

    importer = ImporterFactory.create(filename)
    records = importer.parse(raw_bytes)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{Path(filename).name}"
    saved_path = settings.upload_dir / safe_name
    saved_path.write_bytes(raw_bytes)

    imported = 0
    errors: list[str] = []
    for idx, rec in enumerate(records, start=1):
        norm = {k.lower().strip(): v for k, v in rec.items()}
        try:
            if target == "events":
                title = norm.get("title") or norm.get("nomi") or ""
                district = norm.get("district") or norm.get("hudud") or "Chilonzor"
                address = norm.get("address") or norm.get("manzil") or district
                event_date = norm.get("event_date") or norm.get("sana") or "2026-12-25"
                category = norm.get("category") or norm.get("toifa") or "Ekologiya"
                desc = norm.get("description") or norm.get("tavsif") or "Import qilingan tadbir"
                cap = int(norm.get("capacity") or norm.get("sig'im") or norm.get("sigim") or 15)
                create_event(conn, actor_id, title, category, district, address, event_date, desc, capacity=cap)
                imported += 1
            elif target == "plans":
                title = norm.get("title") or norm.get("nomi") or ""
                plan_date = norm.get("plan_date") or norm.get("sana") or "2026-12-25"
                district = norm.get("district") or norm.get("hudud") or "Chilonzor"
                target_vol = int(norm.get("target_volunteers") or norm.get("maqsad") or 20)
                tasks_text = norm.get("tasks") or norm.get("vazifalar") or "Tayyorgarlik\nO'tkazish"
                create_plan(conn, actor_id, title, plan_date, district, target_vol, tasks_text.replace(";", "\n"))
                imported += 1
            else:
                raise BusinessError("Import turi faqat 'events' yoki 'plans' bo'lishi mumkin.")
        except Exception as exc:
            errors.append(f"{idx}-qator: {exc}")

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    conn.execute(
        """
        INSERT INTO documents (title, doc_type, file_name, file_path, format, uploaded_by, row_count, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (doc_title.strip() or f"Import: {Path(filename).name}", target, Path(filename).name, str(saved_path), ext, actor_id, imported, utc_now_iso()),
    )
    return {"imported": imported, "total_rows": len(records), "errors": errors}


def list_documents(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT d.*, u.full_name AS uploader_name
        FROM documents d JOIN users u ON u.id = d.uploaded_by
        ORDER BY d.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]
