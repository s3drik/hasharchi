"""Hasharchi biznes mantiq qatlami (Service Layer)."""

from __future__ import annotations

import io
import secrets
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
    generate_invite_code,
    generate_otp_code,
    hash_password,
    normalize_phone,
    sign_event_qr_token,
    today_date_iso,
    utc_now_iso,
    verify_event_qr_token,
    verify_password,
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


def _notify_admins(conn: sqlite3.Connection, actor_id: int | None, event_name: str, message: str, audit_details: str) -> None:
    """Barcha faol administratorlarga Telegram orqali xabar navbatga qo'yadi."""
    admins = conn.execute("SELECT id, phone, telegram_chat_id FROM users WHERE role = 'admin' AND is_blocked = 0").fetchall()
    if not admins:
        event_bus.notify(event_name, {"actor_id": actor_id, "audit_details": audit_details}, conn)
        return
    for adm in admins:
        event_bus.notify(
            event_name,
            {
                "actor_id": actor_id,
                "user_id": adm["id"],
                "phone": adm["phone"],
                "telegram_chat_id": adm["telegram_chat_id"],
                "message": message,
                "audit_details": audit_details,
            },
            conn,
        )
    dispatch_outbox(conn)


# =============================================================================
# 1. AUTH, 2-QADAMLI RO'YXATDAN O'TISH VA TELEGRAM OTP
# =============================================================================

def register_volunteer(
    conn: sqlite3.Connection,
    full_name: str,
    raw_phone: str,
    password: str,
) -> dict[str, Any]:
    """Volontyor hisobini yaratadi va Telegram OTP kodi yuboradi (1-qadam)."""
    name = (full_name or "").strip()
    if len(name) < 2:
        raise BusinessError("Ism familiya kamida 2 ta belgidan iborat bo'lishi kerak.")
    phone = normalize_phone(raw_phone)
    if conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone():
        raise BusinessError("Bu telefon raqami allaqachon ro'yxatdan o'tgan.")

    pw_hash = hash_password(password)
    cur = conn.execute(
        """
        INSERT INTO users (full_name, phone, password_hash, role, is_public_profile, is_verified, organizer_status, created_at)
        VALUES (?, ?, ?, 'volunteer', 1, 0, 'none', ?)
        """,
        (name, phone, pw_hash, utc_now_iso()),
    )
    user_id = cur.lastrowid
    otp = issue_otp(conn, phone, user_id=user_id, purpose="verify")
    return {"user_id": user_id, "phone": phone, "otp_code": otp}


def register_organizer(
    conn: sqlite3.Connection,
    full_name: str,
    company_name: str,
    raw_phone: str,
    password: str,
    doc_filename: str = "",
    doc_bytes: bytes = b"",
) -> dict[str, Any]:
    """Tadbir tashkilotchisi ro'yxatdan o'tadi: korxona nomi + ixtiyoriy hujjat + OTP."""
    name = (full_name or "").strip()
    company = (company_name or "").strip()
    if len(name) < 2:
        raise BusinessError("Mas'ul shaxs ism-familiyasi majburiy.")
    if len(company) < 2:
        raise BusinessError("Korxona yoki tashkilot nomi majburiy.")
    if doc_bytes and len(doc_bytes) > 8 * 1024 * 1024:
        raise BusinessError("Hujjat hajmi 8 MB dan oshmasligi kerak.")

    phone = normalize_phone(raw_phone)
    if conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone():
        raise BusinessError("Bu telefon raqami allaqachon ro'yxatdan o'tgan.")

    doc_path_str = ""
    doc_name = ""
    if doc_filename and doc_bytes:
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        safe_name = f"org_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{Path(doc_filename).name}"
        doc_path = settings.upload_dir / safe_name
        doc_path.write_bytes(doc_bytes)
        doc_path_str = str(doc_path)
        doc_name = Path(doc_filename).name

    pw_hash = hash_password(password)
    cur = conn.execute(
        """
        INSERT INTO users (
            full_name, phone, password_hash, role, company_name,
            verification_doc_path, verification_doc_name,
            is_public_profile, is_verified, organizer_status, created_at
        )
        VALUES (?, ?, ?, 'organizer', ?, ?, ?, 0, 0, 'pending', ?)
        """,
        (name, phone, pw_hash, company, doc_path_str, doc_name, utc_now_iso()),
    )
    user_id = cur.lastrowid
    otp = issue_otp(conn, phone, user_id=user_id, purpose="verify")
    _notify_admins(
        conn,
        user_id,
        "organizer_registered",
        f"🆕 Yangi tashkilotchi so'rovi!\nKorxona: {company}\nMas'ul: {name} ({phone})\nTasdiqlash uchun Admin panelga kiring.",
        f"Tashkilotchi so'rovi: {company} ({phone})",
    )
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
            "message": f"Hasharchi tasdiqlash kodingiz: {code} ({settings.otp_ttl_minutes} daqiqa amal qiladi).",
            "audit_details": f"OTP yuborildi: {phone}",
        },
        conn,
    )
    dispatch_outbox(conn)
    return code


def verify_otp(conn: sqlite3.Connection, raw_phone: str, code: str) -> dict[str, Any]:
    """Telefon raqamini OTP kodi bilan tasdiqlaydi (2-qadam)."""
    phone = normalize_phone(raw_phone)
    row = conn.execute(
        "SELECT * FROM otp_codes WHERE phone = ? AND used = 0 ORDER BY id DESC LIMIT 1",
        (phone,),
    ).fetchone()
    if not row:
        raise BusinessError("Faol tasdiqlash kodi topilmadi.")
    if row["expires_at"] < utc_now_iso():
        raise BusinessError("Tasdiqlash kodi muddati tugagan.")
    if row["code"] != (code or "").strip():
        raise BusinessError("Tasdiqlash kodi noto'g'ri.")

    conn.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
    conn.execute("UPDATE users SET is_verified = 1 WHERE phone = ?", (phone,))
    return dict(conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone())


def authenticate_user(conn: sqlite3.Connection, raw_phone: str, password: str) -> dict[str, Any]:
    """Telefon va parol bilan kirishni tekshiradi (5 xato -> 15 daqiqa blok)."""
    phone = normalize_phone(raw_phone)
    user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    if not user:
        raise BusinessError("Telefon raqami yoki parol noto'g'ri.")
    if user["is_blocked"]:
        raise PermissionDeniedError("Hisobingiz administrator tomonidan bloklangan.")

    now = utc_now_iso()
    if user["locked_until"] and user["locked_until"] > now:
        raise BusinessError("Ko'p xato urinish sababli hisob vaqtincha bloklangan.")

    if not verify_password(password, user["password_hash"]):
        attempts = user["failed_attempts"] + 1
        locked_until = add_minutes_iso(settings.lockout_minutes) if attempts >= settings.max_login_attempts else ""
        conn.execute("UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?", (attempts, locked_until, user["id"]))
        if locked_until:
            raise BusinessError(
                f"{settings.max_login_attempts} marta xato parol kiritildi. Hisob {settings.lockout_minutes} daqiqaga bloklandi."
            )
        raise BusinessError("Telefon raqami yoki parol noto'g'ri.")

    if not user["is_verified"]:
        raise BusinessError("Raqamingiz tasdiqlanmagan. Telegram botdan olingan kod bilan tasdiqlang.")

    conn.execute("UPDATE users SET failed_attempts = 0, locked_until = '' WHERE id = ?", (user["id"],))
    return dict(user)


def link_telegram_by_phone(conn: sqlite3.Connection, raw_phone: str, chat_id: str, telegram_username: str = "") -> dict[str, Any] | None:
    """Telegram botda kontakt yuborilganda chat_id va username ni bog'laydi hamda faol OTP ni qaytaradi."""
    phone = normalize_phone(raw_phone)
    user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    if not user:
        return None
    if telegram_username:
        conn.execute(
            "UPDATE users SET telegram_chat_id = ?, telegram_username = ? WHERE id = ?",
            (str(chat_id), telegram_username.strip().lstrip("@"), user["id"]),
        )
    else:
        conn.execute("UPDATE users SET telegram_chat_id = ? WHERE id = ?", (str(chat_id), user["id"]))
    conn.execute(
        "UPDATE notification_outbox SET telegram_chat_id = ? WHERE phone = ? AND telegram_chat_id = ''",
        (str(chat_id), phone),
    )
    pending_otp = conn.execute(
        "SELECT code FROM otp_codes WHERE phone = ? AND used = 0 AND expires_at >= ? ORDER BY id DESC LIMIT 1",
        (phone, utc_now_iso()),
    ).fetchone()
    otp_code = pending_otp["code"] if pending_otp else None
    if not otp_code and not user["is_verified"]:
        otp_code = issue_otp(conn, phone, user_id=user["id"], purpose="verify")
    updated = dict(conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())
    updated["pending_otp"] = otp_code
    return updated


# =============================================================================
# 2. ADMINISTRATOR FUNKSIYALARI
# =============================================================================

def create_sub_admin(conn: sqlite3.Connection, actor: dict[str, Any], full_name: str, raw_phone: str, password: str) -> int:
    """Faqat amaldagi administrator yangi admin hisobi yaratishi mumkin."""
    if actor["role"] != "admin":
        raise PermissionDeniedError("Faqat administrator yangi admin hisobi yarata oladi.")
    phone = normalize_phone(raw_phone)
    if conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone():
        raise BusinessError("Bu raqam tizimda mavjud.")
    cur = conn.execute(
        """
        INSERT INTO users (full_name, phone, password_hash, role, company_name, is_public_profile, is_verified, organizer_status, created_at)
        VALUES (?, ?, ?, 'admin', 'Hasharchi Platform Admin', 0, 1, 'approved', ?)
        """,
        (full_name.strip(), phone, hash_password(password), utc_now_iso()),
    )
    event_bus.notify(
        "admin_created",
        {"actor_id": actor["id"], "audit_details": f"Yangi admin yaratildi: {full_name} ({phone})"},
        conn,
    )
    return cur.lastrowid


def admin_review_organizer(conn: sqlite3.Connection, actor: dict[str, Any], target_user_id: int, decision: str) -> None:
    """Administrator tashkilotchi hisobi va hujjatini tasdiqlaydi yoki rad etadi."""
    if actor["role"] != "admin":
        raise PermissionDeniedError("Faqat administrator tashkilotchini tasdiqlashi mumkin.")
    if decision not in ("approved", "rejected"):
        raise BusinessError("Qaror 'approved' yoki 'rejected' bo'lishi kerak.")
    target = conn.execute("SELECT * FROM users WHERE id = ? AND role = 'organizer'", (target_user_id,)).fetchone()
    if not target:
        raise BusinessError("Tashkilotchi topilmadi.")
    conn.execute("UPDATE users SET organizer_status = ? WHERE id = ?", (decision, target_user_id))
    msg = (
        f"Tabriklaymiz! '{target['company_name']}' tashkilotchi hisobingiz administrator tomonidan tasdiqlandi. Endi tadbir yarata olasiz."
        if decision == "approved"
        else f"'{target['company_name']}' tashkilotchi so'rovingiz hujjatlar tekshiruvidan o'tmadi."
    )
    event_bus.notify(
        f"organizer_{decision}",
        {
            "actor_id": actor["id"],
            "user_id": target_user_id,
            "phone": target["phone"],
            "telegram_chat_id": target["telegram_chat_id"],
            "message": msg,
        },
        conn,
    )
    dispatch_outbox(conn)


def admin_review_event(conn: sqlite3.Connection, actor: dict[str, Any], event_id: int, decision: str, note: str = "") -> None:
    """Administrator tashkilotchi yaratgan tadbirni tasdiqlaydi yoki rad etadi."""
    if actor["role"] != "admin":
        raise PermissionDeniedError("Faqat administrator tadbirni tasdiqlashi mumkin.")
    if decision not in ("approved", "rejected"):
        raise BusinessError("Qaror 'approved' yoki 'rejected' bo'lishi kerak.")
    ev = conn.execute(
        "SELECT e.*, u.phone, u.telegram_chat_id FROM events e JOIN users u ON u.id = e.organizer_id WHERE e.id = ?",
        (event_id,),
    ).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")
    conn.execute("UPDATE events SET approval_status = ?, admin_note = ? WHERE id = ?", (decision, note.strip(), event_id))
    msg = (
        f"'{ev['title']}' tadbiringiz administrator tomonidan tasdiqlandi va portalda ochildi!"
        if decision == "approved"
        else f"'{ev['title']}' tadbiringiz rad etildi. Izoh: {note.strip() or 'Ko`rsatilmagan'}"
    )
    event_bus.notify(
        f"event_{decision}",
        {
            "actor_id": actor["id"],
            "user_id": ev["organizer_id"],
            "phone": ev["phone"],
            "telegram_chat_id": ev["telegram_chat_id"],
            "message": msg,
        },
        conn,
    )
    dispatch_outbox(conn)


# =============================================================================
# 3. TADBIRLAR, MAXSUS HAVOLA, BO'LIMLAR VA ISH BOSHQARUVCHILAR
# =============================================================================

def list_public_events(conn: sqlite3.Connection, city: str = "", category: str = "", query: str = "") -> list[dict[str, Any]]:
    """Faqat administrator tasdiqlagan va ochiq (is_public=1) faol tadbirlarni qaytaradi."""
    sql = """
        SELECT e.*, u.full_name AS organizer_name, u.company_name
        FROM events e
        JOIN users u ON u.id = e.organizer_id
        WHERE e.approval_status = 'approved' AND e.status = 'active' AND e.is_public = 1
    """
    params: list[Any] = []
    if city:
        sql += " AND LOWER(e.city) = LOWER(?)"
        params.append(city.strip())
    if category:
        sql += " AND LOWER(e.category) = LOWER(?)"
        params.append(category.strip())
    if query:
        like = f"%{query.strip()}%"
        sql += " AND (LOWER(e.title) LIKE LOWER(?) OR LOWER(e.description) LIKE LOWER(?) OR LOWER(u.company_name) LIKE LOWER(?))"
        params.extend([like, like, like])
    sql += " ORDER BY e.start_date ASC, e.id DESC"
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    for ev in rows:
        ev["member_count"] = conn.execute("SELECT COUNT(*) FROM enrollments WHERE event_id = ?", (ev["id"],)).fetchone()[0]
        ev["dept_count"] = conn.execute("SELECT COUNT(*) FROM departments WHERE event_id = ?", (ev["id"],)).fetchone()[0]
    return rows


def create_event(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    title: str,
    category: str,
    city: str,
    address: str,
    start_date: str,
    end_date: str,
    description: str,
    qr_enabled: bool = False,
    is_public: bool = True,
    welcome_message: str = "",
) -> dict[str, Any]:
    """Tasdiqlangan tashkilotchi yoki admin yangi tadbir yaratadi (tadbir admin tasdig'iga tushadi)."""
    if actor["role"] not in ("organizer", "admin"):
        raise PermissionDeniedError("Faqat tashkilotchi yoki administrator tadbir yarata oladi.")
    if actor["role"] == "organizer" and actor.get("organizer_status") != "approved":
        raise PermissionDeniedError("Tadbir yaratishdan avval tashkilotchi hisobingiz administrator tomonidan tasdiqlanishi kerak.")
    if not title.strip() or not address.strip() or not start_date.strip():
        raise BusinessError("Tadbir nomi, manzil va boshlanish sanasi majburiy.")

    end_dt = end_date.strip() or start_date.strip()
    if end_dt < start_date.strip():
        raise BusinessError("Tugash sanasi boshlanish sanasidan oldin bo'lishi mumkin emas.")

    invite_code = generate_invite_code()
    approval = "approved" if actor["role"] == "admin" else "pending"
    cur = conn.execute(
        """
        INSERT INTO events (
            title, category, city, address, start_date, end_date, description,
            organizer_id, approval_status, invite_code, is_public, welcome_message, qr_enabled, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (
            title.strip(), category.strip() or "Xalqaro tadbir", city.strip() or "Toshkent",
            address.strip(), start_date.strip(), end_dt, description.strip(),
            actor["id"], approval, invite_code, 1 if is_public else 0, welcome_message.strip(),
            1 if qr_enabled else 0, utc_now_iso(),
        ),
    )
    event_id = cur.lastrowid
    if qr_enabled:
        qr_tok = sign_event_qr_token(event_id)
        conn.execute("UPDATE events SET qr_secret_token = ? WHERE id = ?", (qr_tok, event_id))

    if approval == "pending":
        _notify_admins(
            conn,
            actor["id"],
            "event_created",
            f"🆕 Tasdiqlash uchun yangi tadbir!\nNomi: {title.strip()}\nTashkilot: {actor.get('company_name') or actor['full_name']}\nSana: {start_date.strip()} — {end_dt}",
            f"Tadbir #{event_id} ({approval}): {title}",
        )
    else:
        event_bus.notify(
            "event_created",
            {"actor_id": actor["id"], "audit_details": f"Tadbir #{event_id} ({approval}): {title}"},
            conn,
        )
    return {"id": event_id, "invite_code": invite_code, "approval_status": approval}


def is_event_manager(conn: sqlite3.Connection, event_id: int, user: dict[str, Any] | None) -> bool:
    """Foydalanuvchi tadbir asoschisi, admin yoki biror bo'lim boshqaruvchisi ekanini tekshiradi."""
    if not user:
        return False
    if user["role"] == "admin":
        return True
    ev = conn.execute("SELECT organizer_id FROM events WHERE id = ?", (event_id,)).fetchone()
    if ev and ev["organizer_id"] == user["id"]:
        return True
    lead = conn.execute("SELECT 1 FROM departments WHERE event_id = ? AND lead_user_id = ?", (event_id, user["id"])).fetchone()
    return bool(lead)


def is_event_founder_or_admin(conn: sqlite3.Connection, event_id: int, user: dict[str, Any] | None) -> bool:
    if not user:
        return False
    if user["role"] == "admin":
        return True
    ev = conn.execute("SELECT organizer_id FROM events WHERE id = ?", (event_id,)).fetchone()
    return bool(ev and ev["organizer_id"] == user["id"])


def toggle_event_qr(conn: sqlite3.Connection, event_id: int, actor: dict[str, Any], enabled: bool) -> str:
    """Tadbir asoschisi davomat uchun QR-kod rejimini yoqadi yoki o'chiradi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi QR rejimini o'zgartira oladi.")
    token = sign_event_qr_token(event_id) if enabled else ""
    conn.execute("UPDATE events SET qr_enabled = ?, qr_secret_token = ? WHERE id = ?", (1 if enabled else 0, token, event_id))
    return token


def toggle_event_visibility(conn: sqlite3.Connection, event_id: int, actor: dict[str, Any], is_public: bool) -> None:
    """Tadbir asoschisi tadbirning ochiq (public list) yoki yopiq (faqat havola) holatini o'zgartiradi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi ko'rinish holatini o'zgartira oladi.")
    conn.execute("UPDATE events SET is_public = ? WHERE id = ?", (1 if is_public else 0, event_id))


def set_event_status(conn: sqlite3.Connection, event_id: int, actor: dict[str, Any], new_status: str) -> None:
    """Tadbir asoschisi tadbirni yakunlaydi ('completed') yoki qayta faollashtiradi ('active')."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi tadbir holatini o'zgartira oladi.")
    if new_status not in ("active", "completed"):
        raise BusinessError("Holat faqat 'active' yoki 'completed' bo'lishi mumkin.")
    ev = conn.execute("SELECT title FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")
    if new_status == "completed":
        conn.execute("UPDATE events SET status = 'completed', qr_enabled = 0, qr_secret_token = '' WHERE id = ?", (event_id,))
        members = conn.execute(
            "SELECT u.id, u.phone, u.telegram_chat_id FROM enrollments en JOIN users u ON u.id = en.user_id WHERE en.event_id = ?",
            (event_id,),
        ).fetchall()
        for m in members:
            event_bus.notify(
                "event_completed",
                {
                    "actor_id": actor["id"],
                    "user_id": m["id"],
                    "phone": m["phone"],
                    "telegram_chat_id": m["telegram_chat_id"],
                    "message": f"🎉 '{ev['title']}' tadbiri muvaffaqiyatli yakunlandi! Ishtirokingiz uchun rahmat. Sertifikat va baholarni portalda tekshirishingiz mumkin.",
                    "audit_details": f"Tadbir #{event_id} yakunlandi",
                },
                conn,
            )
        dispatch_outbox(conn)
    else:
        conn.execute("UPDATE events SET status = 'active' WHERE id = ?", (event_id,))
        event_bus.notify("event_reopened", {"actor_id": actor["id"], "audit_details": f"Tadbir #{event_id} qayta faollashtirildi"}, conn)


def update_event_welcome_message(conn: sqlite3.Connection, event_id: int, actor: dict[str, Any], welcome_message: str) -> None:
    """Tadbirga qabul qilinganda volontyorga avtomatik boradigan kutib olish xabarini saqlaydi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi kutib olish xabarini o'zgartira oladi.")
    conn.execute("UPDATE events SET welcome_message = ? WHERE id = ?", (welcome_message.strip(), event_id))


def send_event_message(
    conn: sqlite3.Connection,
    event_id: int,
    actor: dict[str, Any],
    body: str,
    department_id: int | None = None,
) -> dict[str, Any]:
    """Tadbir egasi (barcha yoki tanlangan bo'limga) yoki bo'lim Lead (faqat o'z bo'limiga) xabar yuboradi."""
    text = (body or "").strip()
    if not text:
        raise BusinessError("Xabar matni bo'sh bo'lmasligi kerak.")
    ev = conn.execute("SELECT title FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")

    founder = is_event_founder_or_admin(conn, event_id, actor)
    dept_name = "Barcha bo'limlar"
    if department_id is not None:
        dept = conn.execute("SELECT * FROM departments WHERE id = ? AND event_id = ?", (department_id, event_id)).fetchone()
        if not dept:
            raise BusinessError("Bo'lim topilmadi.")
        if not founder and dept["lead_user_id"] != actor["id"]:
            raise PermissionDeniedError("Siz faqat o'zingiz boshqaradigan bo'limga xabar yubora olasiz.")
        dept_name = dept["name"]
    elif not founder:
        raise PermissionDeniedError("Butun tadbirga faqat tadbir asoschisi xabar yubora oladi.")

    cur = conn.execute(
        "INSERT INTO event_messages (event_id, department_id, sender_id, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (event_id, department_id, actor["id"], text, utc_now_iso()),
    )

    if department_id is not None:
        recipients = conn.execute(
            """
            SELECT u.id, u.phone, u.telegram_chat_id
            FROM enrollments en JOIN users u ON u.id = en.user_id
            WHERE en.event_id = ? AND en.department_id = ?
            """,
            (event_id, department_id),
        ).fetchall()
    else:
        recipients = conn.execute(
            """
            SELECT u.id, u.phone, u.telegram_chat_id
            FROM enrollments en JOIN users u ON u.id = en.user_id
            WHERE en.event_id = ?
            """,
            (event_id,),
        ).fetchall()

    header = f"📢 [{ev['title']} · {dept_name}]\n{actor['full_name']}:\n{text}"
    for r in recipients:
        event_bus.notify(
            "event_broadcast",
            {
                "actor_id": actor["id"],
                "user_id": r["id"],
                "phone": r["phone"],
                "telegram_chat_id": r["telegram_chat_id"],
                "message": header,
                "audit_details": f"Xabar #{cur.lastrowid} -> {dept_name}",
            },
            conn,
        )
    dispatch_outbox(conn)
    return {"id": cur.lastrowid, "recipient_count": len(recipients), "department_name": dept_name}


def join_event(conn: sqlite3.Connection, event_id: int, user_id: int, via: str = "portal") -> dict[str, Any]:
    """Volontyorni tadbirga (saytdan yoki maxsus taklif havolasi orqali) biriktiradi."""
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")
    if ev["approval_status"] != "approved" or ev["status"] != "active":
        raise BusinessError("Bu tadbir hozircha faol yoki tasdiqlangan emas.")
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user or user["is_blocked"]:
        raise PermissionDeniedError("Faol foydalanuvchi topilmadi.")

    existing = conn.execute("SELECT * FROM enrollments WHERE event_id = ? AND user_id = ?", (event_id, user_id)).fetchone()
    if existing:
        return dict(existing)

    cur = conn.execute(
        "INSERT INTO enrollments (event_id, user_id, assigned_role, status, joined_via, created_at) VALUES (?, ?, 'Volontyor', 'joined', ?, ?)",
        (event_id, user_id, via, utc_now_iso()),
    )
    welcome_text = (ev["welcome_message"] or "").strip()
    tg_msg = (
        f"🎉 '{ev['title']}' tadbiriga qabul qilindingiz!\n\n{welcome_text}"
        if welcome_text
        else f"Siz '{ev['title']}' tadbiriga ({ev['start_date']}) qo'shildingiz! Bo'lim va rol tayinlanishini portalda kuzating."
    )
    event_bus.notify(
        "event_joined",
        {
            "user_id": user_id,
            "phone": user["phone"],
            "telegram_chat_id": user["telegram_chat_id"],
            "message": tg_msg,
        },
        conn,
    )
    dispatch_outbox(conn)
    return dict(conn.execute("SELECT * FROM enrollments WHERE id = ?", (cur.lastrowid,)).fetchone())


def join_by_invite_code(conn: sqlite3.Connection, invite_code: str, user_id: int) -> dict[str, Any]:
    """Maxsus taklif havolasi (/join/{invite_code}) orqali volontyorni tadbirga biriktiradi."""
    ev = conn.execute("SELECT * FROM events WHERE invite_code = ?", (invite_code.strip(),)).fetchone()
    if not ev:
        raise BusinessError("Taklif havolasi noto'g'ri yoki eskirgan.")
    enrollment = join_event(conn, ev["id"], user_id, via="invite_link")
    return {"event": dict(ev), "enrollment": enrollment}


def create_department(
    conn: sqlite3.Connection,
    event_id: int,
    actor: dict[str, Any],
    name: str,
    location: str = "",
    capacity: int = 10,
    description: str = "",
) -> int:
    """Tadbir ichida bo'lim yaratadi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi bo'lim yarata oladi.")
    if not name.strip():
        raise BusinessError("Bo'lim nomi kiritilishi shart.")
    cur = conn.execute(
        "INSERT INTO departments (event_id, name, location, capacity, description) VALUES (?, ?, ?, ?, ?)",
        (event_id, name.strip(), location.strip(), max(1, capacity), description.strip()),
    )
    return cur.lastrowid


def update_department(
    conn: sqlite3.Connection,
    event_id: int,
    department_id: int,
    actor: dict[str, Any],
    name: str,
    location: str = "",
    capacity: int = 10,
    description: str = "",
) -> None:
    """Mavjud bo'lim nomi, joylashuvi, sig'imi va tavsifini tahrirlaydi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi bo'limni tahrirlay oladi.")
    if not name.strip():
        raise BusinessError("Bo'lim nomi bo'sh bo'lmasligi kerak.")
    row = conn.execute("SELECT id FROM departments WHERE id = ? AND event_id = ?", (department_id, event_id)).fetchone()
    if not row:
        raise BusinessError("Bo'lim topilmadi.")
    conn.execute(
        "UPDATE departments SET name = ?, location = ?, capacity = ?, description = ? WHERE id = ?",
        (name.strip(), location.strip(), max(1, capacity), description.strip(), department_id),
    )


def delete_department(conn: sqlite3.Connection, event_id: int, department_id: int, actor: dict[str, Any]) -> None:
    """Bo'limni o'chiradi (a'zolarning department_id si avtomatik NULL bo'ladi)."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi bo'limni o'chira oladi.")
    conn.execute("DELETE FROM departments WHERE id = ? AND event_id = ?", (department_id, event_id))


def assign_member_to_department(
    conn: sqlite3.Connection,
    event_id: int,
    actor: dict[str, Any],
    member_user_id: int,
    department_id: int,
    assigned_role: str = "Volontyor",
    make_lead: bool = False,
) -> None:
    """Tadbir asoschisi volontyorni bo'limga, rolga biriktiradi va xohlasa bo'lim boshqaruvchisi etib tayinlaydi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi rollar va bo'limlarni taqsimlay oladi.")
    dept = conn.execute("SELECT * FROM departments WHERE id = ? AND event_id = ?", (department_id, event_id)).fetchone()
    if not dept:
        raise BusinessError("Bo'lim topilmadi.")
    enr = conn.execute("SELECT * FROM enrollments WHERE event_id = ? AND user_id = ?", (event_id, member_user_id)).fetchone()
    if not enr:
        raise BusinessError("Bu foydalanuvchi hali tadbirga biriktirilmagan.")

    role_label = assigned_role.strip() or ("Bo'lim boshqaruvchisi" if make_lead else "Volontyor")
    conn.execute(
        "UPDATE enrollments SET department_id = ?, assigned_role = ? WHERE id = ?",
        (department_id, role_label, enr["id"]),
    )
    if make_lead:
        conn.execute("UPDATE departments SET lead_user_id = ? WHERE id = ?", (member_user_id, department_id))

    user = conn.execute("SELECT phone, telegram_chat_id FROM users WHERE id = ?", (member_user_id,)).fetchone()
    ev = conn.execute("SELECT title FROM events WHERE id = ?", (event_id,)).fetchone()
    event_bus.notify(
        "department_assigned",
        {
            "actor_id": actor["id"],
            "user_id": member_user_id,
            "phone": user["phone"],
            "telegram_chat_id": user["telegram_chat_id"],
            "message": f"'{ev['title']}' tadbirida siz '{dept['name']}' bo'limiga '{role_label}' sifatida tayinlandingiz.",
        },
        conn,
    )
    dispatch_outbox(conn)


# =============================================================================
# 4. DAVOMAT: VOLONTYOR QR SKANERI (IXTIYORIY) VA ISH BOSHQARUVCHI TICK
# =============================================================================

def generate_qr_png_bytes(qr_token: str) -> bytes:
    img = qrcode.make(qr_token)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _upsert_attendance(
    conn: sqlite3.Connection,
    event_id: int,
    target_user_id: int,
    action: str,
    method: str,
    marked_by: int,
    work_date: str | None = None,
    ts_iso: str | None = None,
) -> dict[str, Any]:
    if action not in ("check_in", "check_out"):
        raise BusinessError("Amal 'check_in' yoki 'check_out' bo'lishi kerak.")
    enr = conn.execute("SELECT * FROM enrollments WHERE event_id = ? AND user_id = ?", (event_id, target_user_id)).fetchone()
    if not enr:
        raise BusinessError("Volontyor bu tadbirga biriktirilmagan.")

    wdate = work_date or today_date_iso()
    ts = ts_iso or utc_now_iso()
    rec = conn.execute(
        "SELECT * FROM attendance_records WHERE event_id = ? AND user_id = ? AND work_date = ?",
        (event_id, target_user_id, wdate),
    ).fetchone()

    if action == "check_in":
        if rec:
            conn.execute(
                "UPDATE attendance_records SET check_in_at = ?, method = ?, marked_by = ?, department_id = ? WHERE id = ?",
                (ts, method, marked_by, enr["department_id"], rec["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO attendance_records (event_id, user_id, department_id, work_date, check_in_at, method, marked_by)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, target_user_id, enr["department_id"], wdate, ts, method, marked_by),
            )
        return {"user_id": target_user_id, "work_date": wdate, "check_in_at": ts, "worked_hours": 0.0, "method": method}

    if not rec or not rec["check_in_at"]:
        raise BusinessError("Avval kelish vaqti (Check-in) belgilanishi kerak.")
    t_in = datetime.fromisoformat(rec["check_in_at"])
    t_out = datetime.fromisoformat(ts)
    if t_out < t_in:
        raise BusinessError("Ketish vaqti kelish vaqtidan oldin bo'lishi mumkin emas.")
    hours = round((t_out - t_in).total_seconds() / 3600.0, 2)
    conn.execute(
        "UPDATE attendance_records SET check_out_at = ?, worked_hours = ?, method = ?, marked_by = ? WHERE id = ?",
        (ts, hours, method, marked_by, rec["id"]),
    )
    return {"user_id": target_user_id, "work_date": wdate, "check_out_at": ts, "worked_hours": hours, "method": method}


def volunteer_qr_checkin(
    conn: sqlite3.Connection,
    event_id: int,
    volunteer: dict[str, Any],
    scanned_token: str,
    action: str = "check_in",
    work_date: str | None = None,
    ts_iso: str | None = None,
) -> dict[str, Any]:
    """Agar tadbirda QR yoqilgan bo'lsa, volontyor kelib tadbir QR kodini skanerlab vaqtini saqlaydi."""
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")
    if not ev["qr_enabled"]:
        raise BusinessError("Bu tadbirda QR-kodli davomat yoqilmagan. Ish boshqaruvchi jadvalda belgilaydi.")
    eid_from_tok = verify_event_qr_token(scanned_token)
    if eid_from_tok != event_id or scanned_token.strip() != ev["qr_secret_token"]:
        raise BusinessError("QR-kod ushbu tadbirga mos emas yoki eskirgan.")
    return _upsert_attendance(conn, event_id, volunteer["id"], action, "qr_volunteer", volunteer["id"], work_date, ts_iso)


def lead_tick_attendance(
    conn: sqlite3.Connection,
    event_id: int,
    actor: dict[str, Any],
    target_user_id: int,
    action: str,
    work_date: str | None = None,
    ts_iso: str | None = None,
) -> dict[str, Any]:
    """Ish boshqaruvchi (bo'lim lead) yoki tadbir asoschisi jadvalda volontyor davomatini belgilaydi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        enr = conn.execute("SELECT department_id FROM enrollments WHERE event_id = ? AND user_id = ?", (event_id, target_user_id)).fetchone()
        dept_id = enr["department_id"] if enr else None
        is_dept_lead = bool(
            dept_id and conn.execute("SELECT 1 FROM departments WHERE id = ? AND lead_user_id = ?", (dept_id, actor["id"])).fetchone()
        )
        if not is_dept_lead:
            raise PermissionDeniedError("Faqat tadbir asoschisi yoki o'z bo'limingiz ish boshqaruvchisi davomat belgilashi mumkin.")
    return _upsert_attendance(conn, event_id, target_user_id, action, "lead_tick", actor["id"], work_date, ts_iso)


# =============================================================================
# 5. PLANLAR, SERTIFIKATLAR VA VOLONTYOR PUBLIC PORTFOLIOSI
# =============================================================================

def add_event_plan(conn: sqlite3.Connection, event_id: int, actor: dict[str, Any], title: str, due_date: str, dept_name: str = "Umumiy") -> int:
    if not is_event_manager(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi yoki bo'lim boshqaruvchisi reja qo'sha oladi.")
    if not title.strip():
        raise BusinessError("Reja bandi nomi majburiy.")
    cur = conn.execute(
        "INSERT INTO event_plans (event_id, title, due_date, department_name, is_done, created_by, created_at) VALUES (?, ?, ?, ?, 0, ?, ?)",
        (event_id, title.strip(), due_date.strip() or today_date_iso(), dept_name.strip() or "Umumiy", actor["id"], utc_now_iso()),
    )
    return cur.lastrowid


def toggle_event_plan(conn: sqlite3.Connection, event_id: int, plan_id: int, actor: dict[str, Any]) -> None:
    if not is_event_manager(conn, event_id, actor):
        raise PermissionDeniedError("Rejani o'zgartirish huquqi yo'q.")
    row = conn.execute("SELECT is_done FROM event_plans WHERE id = ? AND event_id = ?", (plan_id, event_id)).fetchone()
    if row:
        conn.execute("UPDATE event_plans SET is_done = ? WHERE id = ?", (0 if row["is_done"] else 1, plan_id))


def issue_certificate(
    conn: sqlite3.Connection,
    event_id: int,
    actor: dict[str, Any],
    volunteer_id: int,
    title: str = "Faol ko'ngillilik sertifikati",
    rating: int = 5,
    review_text: str = "",
) -> dict[str, Any]:
    """Tadbir asoschisi volontyorga sertifikat va baho/review yuboradi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi sertifikat bera oladi.")
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    enr = conn.execute("SELECT * FROM enrollments WHERE event_id = ? AND user_id = ?", (event_id, volunteer_id)).fetchone()
    if not ev or not enr:
        raise BusinessError("Volontyor ushbu tadbirga biriktirilmagan.")

    hours = conn.execute(
        "SELECT COALESCE(SUM(worked_hours), 0) FROM attendance_records WHERE event_id = ? AND user_id = ?",
        (event_id, volunteer_id),
    ).fetchone()[0]
    rating_clamped = max(1, min(5, int(rating)))
    cert_code = f"CERT-{event_id}-{volunteer_id}-{secrets.token_hex(3).upper()}"
    now = utc_now_iso()

    existing = conn.execute("SELECT id, cert_code FROM certificates WHERE event_id = ? AND user_id = ?", (event_id, volunteer_id)).fetchone()
    if existing:
        cert_code = existing["cert_code"]
        conn.execute(
            "UPDATE certificates SET title = ?, hours_completed = ?, rating = ?, review_text = ?, issued_at = ? WHERE id = ?",
            (title.strip() or "Faol ko'ngillilik sertifikati", round(hours, 2), rating_clamped, review_text.strip(), now, existing["id"]),
        )
    else:
        conn.execute(
            """
            INSERT INTO certificates (event_id, user_id, cert_code, title, hours_completed, rating, review_text, issued_by, issued_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, volunteer_id, cert_code, title.strip() or "Faol ko'ngillilik sertifikati", round(hours, 2), rating_clamped, review_text.strip(), actor["id"], now),
        )

    vol = conn.execute("SELECT phone, telegram_chat_id FROM users WHERE id = ?", (volunteer_id,)).fetchone()
    event_bus.notify(
        "certificate_issued",
        {
            "actor_id": actor["id"],
            "user_id": volunteer_id,
            "phone": vol["phone"],
            "telegram_chat_id": vol["telegram_chat_id"],
            "message": f"Tabriklaymiz! '{ev['title']}' tadbiri uchun sizga sertifikat ({cert_code}) va baho berildi.",
        },
        conn,
    )
    dispatch_outbox(conn)
    return {"cert_code": cert_code, "hours_completed": round(hours, 2)}


def get_volunteer_public_profile(conn: sqlite3.Connection, user_id: int) -> dict[str, Any] | None:
    """Volontyorning ochiq (public) sahifasi: bio, ko'nikmalar, eski sertifikatlar va reviewlar."""
    user = conn.execute("SELECT * FROM users WHERE id = ? AND role = 'volunteer'", (user_id,)).fetchone()
    if not user:
        return None
    certs = [
        dict(c)
        for c in conn.execute(
            """
            SELECT c.*, e.title AS event_title, e.start_date, e.city, u.company_name
            FROM certificates c
            JOIN events e ON e.id = c.event_id
            JOIN users u ON u.id = e.organizer_id
            WHERE c.user_id = ?
            ORDER BY c.issued_at DESC
            """,
            (user_id,),
        ).fetchall()
    ]
    past_events = [
        dict(r)
        for r in conn.execute(
            """
            SELECT e.id, e.title, e.start_date, e.end_date, e.city, d.name AS dept_name, en.assigned_role,
                   COALESCE((SELECT SUM(ar.worked_hours) FROM attendance_records ar WHERE ar.event_id = e.id AND ar.user_id = en.user_id), 0) AS hours
            FROM enrollments en
            JOIN events e ON e.id = en.event_id
            LEFT JOIN departments d ON d.id = en.department_id
            WHERE en.user_id = ?
            ORDER BY e.start_date DESC
            """,
            (user_id,),
        ).fetchall()
    ]
    total_hours = round(sum(p["hours"] for p in past_events), 2)
    return {"volunteer": dict(user), "certificates": certs, "events": past_events, "total_hours": total_hours}


# =============================================================================
# 6. TADBIR JADVALLARI VA HUJJATLAR IMPORT / EKSPORT
# =============================================================================

def export_event_table(
    conn: sqlite3.Connection,
    event_id: int,
    dataset: str,
    fmt: str,
    department_id: int | None = None,
) -> tuple[bytes, str, str]:
    """Tadbir bo'limlari, ishtirokchilari yoki davomat jadvalini .xlsx/.csv/.json/.pdf ga eksport qiladi."""
    ev = conn.execute("SELECT title FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        raise BusinessError("Tadbir topilmadi.")
    exporter = ExporterFactory.create(fmt)

    if dataset == "attendance":
        title = f"{ev['title']} — Davomat jadvali"
        headers = ["Volontyor", "Telefon", "Bo'lim", "Rol", "Sana", "Keldi", "Ketdi", "Soat", "Usul"]
        sql = """
            SELECT u.full_name, u.phone, COALESCE(d.name, 'Tayinlanmagan') AS dept_name,
                   en.assigned_role, ar.work_date, ar.check_in_at, ar.check_out_at, ar.worked_hours, ar.method
            FROM attendance_records ar
            JOIN users u ON u.id = ar.user_id
            JOIN enrollments en ON en.event_id = ar.event_id AND en.user_id = ar.user_id
            LEFT JOIN departments d ON d.id = ar.department_id
            WHERE ar.event_id = ?
        """
        params: list[Any] = [event_id]
        if department_id:
            sql += " AND ar.department_id = ?"
            params.append(department_id)
        sql += " ORDER BY ar.work_date DESC, u.full_name ASC"
        rows = [[r["full_name"], r["phone"], r["dept_name"], r["assigned_role"], r["work_date"], r["check_in_at"], r["check_out_at"], r["worked_hours"], r["method"]] for r in conn.execute(sql, params).fetchall()]
    elif dataset == "members":
        title = f"{ev['title']} — Bo'limlar va volontyorlar"
        headers = ["Volontyor", "Telefon", "Bo'lim", "Rol", "Manba", "Qo'shilgan"]
        sql = """
            SELECT u.full_name, u.phone, COALESCE(d.name, 'Tayinlanmagan') AS dept_name,
                   en.assigned_role, en.joined_via, en.created_at
            FROM enrollments en
            JOIN users u ON u.id = en.user_id
            LEFT JOIN departments d ON d.id = en.department_id
            WHERE en.event_id = ?
        """
        params = [event_id]
        if department_id:
            sql += " AND en.department_id = ?"
            params.append(department_id)
        sql += " ORDER BY dept_name ASC, u.full_name ASC"
        rows = [[r["full_name"], r["phone"], r["dept_name"], r["assigned_role"], r["joined_via"], r["created_at"][:10]] for r in conn.execute(sql, params).fetchall()]
    elif dataset == "departments":
        title = f"{ev['title']} — Bo'limlar ro'yxati"
        headers = ["ID", "Bo'lim nomi", "Joylashuv", "Sig'im", "Ish boshqaruvchi", "Biriktirilganlar"]
        depts = conn.execute(
            """
            SELECT d.*, u.full_name AS lead_name,
                   (SELECT COUNT(*) FROM enrollments e WHERE e.department_id = d.id) AS member_cnt
            FROM departments d LEFT JOIN users u ON u.id = d.lead_user_id
            WHERE d.event_id = ? ORDER BY d.id
            """,
            (event_id,),
        ).fetchall()
        rows = [[d["id"], d["name"], d["location"], d["capacity"], d["lead_name"] or "Tayinlanmagan", d["member_cnt"]] for d in depts]
    else:
        raise BusinessError("Jadval turi faqat attendance, members yoki departments bo'lishi mumkin.")

    content = exporter.export(title, headers, rows)
    filename = f"event_{event_id}_{dataset}.{exporter.extension}"
    return content, exporter.content_type, filename


def import_event_table(
    conn: sqlite3.Connection,
    event_id: int,
    actor: dict[str, Any],
    filename: str,
    raw_bytes: bytes,
    target: str,
    doc_title: str = "",
) -> dict[str, Any]:
    """Excel (.xlsx), CSV yoki JSON fayldan bo'limlar yoki planlarni tadbir ichiga import qiladi."""
    if not is_event_founder_or_admin(conn, event_id, actor):
        raise PermissionDeniedError("Faqat tadbir asoschisi jadval import qila oladi.")
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise BusinessError("Fayl hajmi 5 MB dan oshmasligi kerak.")

    importer = ImporterFactory.create(filename)
    records = importer.parse(raw_bytes)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"ev{event_id}_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{Path(filename).name}"
    saved_path = settings.upload_dir / safe_name
    saved_path.write_bytes(raw_bytes)

    imported = 0
    errors: list[str] = []
    for idx, rec in enumerate(records, start=1):
        norm = {k.lower().strip(): v for k, v in rec.items()}
        try:
            if target == "departments":
                name = norm.get("name") or norm.get("nomi") or norm.get("bo'lim") or ""
                loc = norm.get("location") or norm.get("joylashuv") or ""
                cap = int(norm.get("capacity") or norm.get("sig'im") or norm.get("sigim") or 10)
                desc = norm.get("description") or norm.get("tavsif") or ""
                create_department(conn, event_id, actor, name, loc, cap, desc)
                imported += 1
            elif target == "plans":
                title = norm.get("title") or norm.get("nomi") or ""
                due = norm.get("due_date") or norm.get("sana") or today_date_iso()
                dept_name = norm.get("department") or norm.get("bo'lim") or "Umumiy"
                add_event_plan(conn, event_id, actor, title, due, dept_name)
                imported += 1
            else:
                raise BusinessError("Import turi faqat 'departments' yoki 'plans' bo'lishi mumkin.")
        except Exception as exc:
            errors.append(f"{idx}-qator: {exc}")

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    conn.execute(
        """
        INSERT INTO documents (event_id, title, doc_type, file_name, file_path, format, uploaded_by, row_count, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (event_id, doc_title.strip() or Path(filename).name, target, Path(filename).name, str(saved_path), ext, actor["id"], imported, utc_now_iso()),
    )
    return {"imported": imported, "total_rows": len(records), "errors": errors}
