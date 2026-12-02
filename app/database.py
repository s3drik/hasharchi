"""SQLite ma'lumotlar bazasi sxemasi, ulanish boshqaruvi va boshlang'ich namunaviy ma'lumotlar."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import settings
from app.security import hash_password, sign_qr_payload, utc_now_iso


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'volunteer',
    district TEXT NOT NULL DEFAULT 'Chilonzor',
    skills TEXT NOT NULL DEFAULT '',
    is_verified INTEGER NOT NULL DEFAULT 0,
    is_blocked INTEGER NOT NULL DEFAULT 0,
    organizer_approved INTEGER NOT NULL DEFAULT 0,
    telegram_chat_id TEXT DEFAULT '',
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS otp_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL,
    code TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'verify',
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    district TEXT NOT NULL,
    address TEXT NOT NULL,
    event_date TEXT NOT NULL,
    description TEXT NOT NULL,
    required_gear TEXT NOT NULL DEFAULT '',
    organizer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shift_id INTEGER NOT NULL REFERENCES shifts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK(capacity > 0)
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    shift_id INTEGER NOT NULL REFERENCES shifts(id) ON DELETE CASCADE,
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending',
    rejection_reason TEXT NOT NULL DEFAULT '',
    qr_token TEXT NOT NULL DEFAULT '',
    check_in_at TEXT NOT NULL DEFAULT '',
    check_out_at TEXT NOT NULL DEFAULT '',
    worked_hours REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    body TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Tadbir',
    event_id INTEGER REFERENCES events(id) ON DELETE SET NULL,
    author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    published_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    plan_date TEXT NOT NULL,
    district TEXT NOT NULL,
    target_volunteers INTEGER NOT NULL DEFAULT 20,
    status TEXT NOT NULL DEFAULT 'planned',
    checklist_json TEXT NOT NULL DEFAULT '[]',
    event_id INTEGER REFERENCES events(id) ON DELETE SET NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    format TEXT NOT NULL,
    uploaded_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    row_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    phone TEXT NOT NULL DEFAULT '',
    telegram_chat_id TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT 'telegram',
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    sent_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """SQLite ulanishini Row factory bilan ochadi."""
    target = db_path or settings.db_path
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Tranzaksiya boshqaruvchi kontekst menejeri."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Ma'lumotlar bazasi jadvallarini yaratadi va zarur bo'lsa boshlang'ich ma'lumotlarni kiritadi."""
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        if seed:
            _seed_if_empty(conn)


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if count > 0:
        return

    now = utc_now_iso()
    users = [
        ("Admin Hasharchi", "+998901000001", hash_password("Admin123!"), "admin", "Yunusobod", "Boshqaruv, audit", 1, 0, 1, "100001"),
        ("Kamola Alimova (Tashkilotchi)", "+998901000002", hash_password("Org12345!"), "organizer", "Chilonzor", "Logistika, muvofiqlashtirish", 1, 0, 1, "100002"),
        ("Sardor Toshqulov (Ko'ngilli)", "+998901000003", hash_password("Vol12345!"), "volunteer", "Chilonzor", "IT, birinchi yordam, foto", 1, 0, 0, "100003"),
        ("Aziza Karimova (Ko'ngilli)", "+998901000004", hash_password("Vol12345!"), "volunteer", "Mirzo Ulug'bek", "Ekologiya, tarjima", 1, 0, 0, "100004"),
    ]
    for u in users:
        conn.execute(
            """
            INSERT INTO users (full_name, phone, password_hash, role, district, skills,
                               is_verified, is_blocked, organizer_approved, telegram_chat_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*u, now),
        )

    org_id = conn.execute("SELECT id FROM users WHERE phone = '+998901000002'").fetchone()["id"]
    vol1_id = conn.execute("SELECT id FROM users WHERE phone = '+998901000003'").fetchone()["id"]
    vol2_id = conn.execute("SELECT id FROM users WHERE phone = '+998901000004'").fetchone()["id"]

    events = [
        (
            "Bo'rijar ariq bo'yini tozalash va ko'kalamzorlashtirish",
            "Ekologiya",
            "Chilonzor",
            "Chilonzor tumani, 4-mavze, Bo'rijar kanali yoqasi",
            "2026-12-12",
            "Mahalla faollari va talabalar bilan birgalikda kanal yoqasini chiqindilardan tozalash va 60 ta manzarali ko'chat ekish hashari.",
            "Qo'lqop, qulay poyabzal, suv idishi",
            org_id,
            "active",
        ),
        (
            "TATU kutubxonasi uchun kitoblarni saralash aksiyasi",
            "Ta'lim",
            "Yunusobod",
            "Amir Temur shoh ko'chasi, 108-uy, TATU asosiy binosi",
            "2026-12-15",
            "Yangi kelgan o'quv adabiyotlarini bo'limlar bo'yicha kataloglash, stikerlash va javonlarga joylashtirish.",
            "Noutbuk (ixtiyoriy), bloknot",
            org_id,
            "active",
        ),
        (
            "Mehr-saxovat markazida qishki kiyim-kechak tarqatish",
            "Ijtimoiy",
            "Mirzo Ulug'bek",
            "Buyuk Ipak Yo'li ko'chasi, 45-uy",
            "2026-12-19",
            "Kam ta'minlangan oilalar uchun yig'ilgan issiq kiyim va oziq-ovqat paketlarini qadoqlash hamda tarqatish.",
            "Issiq kiyim, shaxsni tasdiqlovchi hujjat",
            org_id,
            "active",
        ),
    ]
    event_ids = []
    for ev in events:
        cur = conn.execute(
            """
            INSERT INTO events (title, category, district, address, event_date, description, required_gear, organizer_id, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*ev, now),
        )
        event_ids.append(cur.lastrowid)

    shifts_roles = [
        (event_ids[0], "Ertalabki smena", "09:00", "13:00", [("Ko'chat ekish", 15), ("Qabulxona va QR nazorat", 3), ("Logistika", 5)]),
        (event_ids[0], "Tushdan keyingi smena", "14:00", "17:00", [("Hududni tozalash", 12), ("Foto/Media", 2)]),
        (event_ids[1], "Asosiy smena", "10:00", "14:00", [("Kataloglash", 8), ("Saralash", 10)]),
        (event_ids[2], "Paketlash smenasi", "09:30", "13:30", [("Qadoqlash", 10), ("Tarqatish", 6)]),
    ]
    first_shift_id = None
    first_role_id = None
    for eid, stitle, sstart, send, rlist in shifts_roles:
        scur = conn.execute(
            "INSERT INTO shifts (event_id, title, start_time, end_time) VALUES (?, ?, ?, ?)",
            (eid, stitle, sstart, send),
        )
        sid = scur.lastrowid
        if first_shift_id is None:
            first_shift_id = sid
        for rname, cap in rlist:
            rcur = conn.execute(
                "INSERT INTO roles (shift_id, name, capacity) VALUES (?, ?, ?)",
                (sid, rname, cap),
            )
            if first_role_id is None:
                first_role_id = rcur.lastrowid

    app_cur = conn.execute(
        """
        INSERT INTO applications (user_id, event_id, shift_id, role_id, status, qr_token, created_at)
        VALUES (?, ?, ?, ?, 'approved', '', ?)
        """,
        (vol1_id, event_ids[0], first_shift_id, first_role_id, now),
    )
    app_id = app_cur.lastrowid
    qr_tok = sign_qr_payload(app_id, vol1_id, event_ids[0])
    conn.execute("UPDATE applications SET qr_token = ? WHERE id = ?", (qr_tok, app_id))

    conn.execute(
        """
        INSERT INTO applications (user_id, event_id, shift_id, role_id, status, qr_token, check_in_at, check_out_at, worked_hours, created_at)
        VALUES (?, ?, ?, ?, 'approved', ?, '2026-11-28T09:00:00+00:00', '2026-11-28T13:00:00+00:00', 4.0, ?)
        """,
        (vol2_id, event_ids[0], first_shift_id, first_role_id, sign_qr_payload(2, vol2_id, event_ids[0]), now),
    )

    news_items = [
        (
            "Dekabr oyi hasharlar mavsumi ochildi!",
            "Toshkentning 3 ta tumanida 12–19 dekabr kunlari katta ko'ngillilar tadbirlari rejalashtirildi.",
            "Bo'rijar kanali bo'yida 60 ta ko'chat ekish, TATU kutubxonasi kitoblarini saralash va Mehr-saxovat aksiyasiga ro'yxatdan o'tish ochiq. Telegram bot orqali eslatmalar avtomatik yuboriladi.",
            "E'lon",
            event_ids[0],
            org_id,
            now,
        ),
        (
            "QR-kod orqali davomat va soatlar hisobi ishga tushdi",
            "Endi tadbirga kelish va ketish bir soniyada QR skaner orqali qayd etiladi.",
            "Har bir tasdiqlangan ko'ngilli profilida va Telegram botida shaxsiy QR chiptasini ko'radi. Tashkilotchi kelish/ketish vaqtini belgilagach, ishlangan soatlar avtomatik PDF hisobotga tushadi.",
            "Yangilanish",
            None,
            org_id,
            now,
        ),
    ]
    conn.executemany(
        "INSERT INTO news (title, summary, body, category, event_id, author_id, published_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        news_items,
    )

    plan_items = [
        (
            "Bo'rijar ekologik hashari — tayyorgarlik rejasi",
            "2026-12-12",
            "Chilonzor",
            25,
            "in_progress",
            json.dumps([
                {"task": "60 ta ko'chat va belkuraklarni yetkazish", "done": True},
                {"task": "Ko'ngillilarni 2 smenaga taqsimlash", "done": True},
                {"task": "QR nazorat punktini tayyorlash", "done": False},
                {"task": "Tadbir yakunida PDF hisobot chiqarish", "done": False},
            ], ensure_ascii=False),
            event_ids[0],
            org_id,
            now,
        ),
        (
            "TATU kitobxonlar aksiyasi — logistika rejasi",
            "2026-12-15",
            "Yunusobod",
            18,
            "planned",
            json.dumps([
                {"task": "Kutubxona bilan xonalarni kelishish", "done": True},
                {"task": "Excel ro'yxatdan kitob toifalarini import qilish", "done": False},
                {"task": "Telegram bot orqali eslatma yuborish", "done": False},
            ], ensure_ascii=False),
            event_ids[1],
            org_id,
            now,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO plans (title, plan_date, district, target_volunteers, status, checklist_json, event_id, owner_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        plan_items,
    )
