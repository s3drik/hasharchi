"""Ma'lumotlar bazasi qatlami: SQLite (lokal/test) va PostgreSQL (Render production) adapteri."""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import settings
from app.security import hash_password, normalize_phone, utc_now_iso


SQLITE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'volunteer',
    company_name TEXT NOT NULL DEFAULT '',
    verification_doc_path TEXT NOT NULL DEFAULT '',
    verification_doc_name TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    languages TEXT NOT NULL DEFAULT 'O''zbek',
    district TEXT NOT NULL DEFAULT 'Toshkent',
    skills TEXT NOT NULL DEFAULT '',
    external_certificates TEXT NOT NULL DEFAULT '',
    is_public_profile INTEGER NOT NULL DEFAULT 1,
    is_verified INTEGER NOT NULL DEFAULT 0,
    is_blocked INTEGER NOT NULL DEFAULT 0,
    organizer_status TEXT NOT NULL DEFAULT 'none',
    telegram_chat_id TEXT NOT NULL DEFAULT '',
    telegram_username TEXT NOT NULL DEFAULT '',
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT NOT NULL DEFAULT '',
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
    city TEXT NOT NULL DEFAULT 'Toshkent',
    address TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    description TEXT NOT NULL,
    organizer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    approval_status TEXT NOT NULL DEFAULT 'pending',
    admin_note TEXT NOT NULL DEFAULT '',
    invite_code TEXT NOT NULL UNIQUE,
    is_public INTEGER NOT NULL DEFAULT 1,
    welcome_message TEXT NOT NULL DEFAULT '',
    qr_enabled INTEGER NOT NULL DEFAULT 0,
    qr_secret_token TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    capacity INTEGER NOT NULL DEFAULT 10 CHECK(capacity > 0),
    lead_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    assigned_role TEXT NOT NULL DEFAULT 'Volontyor',
    status TEXT NOT NULL DEFAULT 'joined',
    joined_via TEXT NOT NULL DEFAULT 'portal',
    created_at TEXT NOT NULL,
    UNIQUE(event_id, user_id)
);

CREATE TABLE IF NOT EXISTS attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    work_date TEXT NOT NULL,
    check_in_at TEXT NOT NULL DEFAULT '',
    check_out_at TEXT NOT NULL DEFAULT '',
    worked_hours REAL NOT NULL DEFAULT 0.0,
    method TEXT NOT NULL DEFAULT 'manual',
    marked_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    UNIQUE(event_id, user_id, work_date)
);

CREATE TABLE IF NOT EXISTS event_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    due_date TEXT NOT NULL,
    department_name TEXT NOT NULL DEFAULT 'Umumiy',
    is_done INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    department_id INTEGER REFERENCES departments(id) ON DELETE CASCADE,
    sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS certificates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cert_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    hours_completed REAL NOT NULL DEFAULT 0.0,
    rating INTEGER NOT NULL DEFAULT 5,
    review_text TEXT NOT NULL DEFAULT '',
    issued_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    issued_at TEXT NOT NULL,
    UNIQUE(event_id, user_id)
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER REFERENCES events(id) ON DELETE CASCADE,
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

PG_SCHEMA_STATEMENTS = [
    stmt.strip()
    for stmt in SQLITE_SCHEMA_SQL.replace("PRAGMA foreign_keys = ON;", "")
    .replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    .replace(" REAL ", " DOUBLE PRECISION ")
    .split(";")
    if stmt.strip()
]


class CompatRow(dict):
    """Ham ustun nomi (row['col']), ham indeks (row[0]) orqali ishlovchi satr klassi."""

    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        super().__init__(pairs)
        self._values = [v for _, v in pairs]

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _compat_row_factory(cursor: Any):
    cols = [d.name for d in (cursor.description or [])]

    def make_row(values: tuple[Any, ...]) -> CompatRow:
        return CompatRow(list(zip(cols, values)))

    return make_row


class PgCursorWrapper:
    """SQLite cursor interfeysiga mos PostgreSQL cursor qobig'i."""

    def __init__(self, cur: Any, lastrowid: int | None = None) -> None:
        self._cur = cur
        self.lastrowid = lastrowid

    def fetchone(self) -> Any:
        return self._cur.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cur.fetchall()


class PgConnectionAdapter:
    """Adapter patterni: SQLite uslubidagi SQL so'rovlarni PostgreSQL (psycopg) ga moslaydi."""

    _INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", re.IGNORECASE)
    _INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\b", re.IGNORECASE)

    def __init__(self, pg_conn: Any) -> None:
        self._conn = pg_conn

    def execute(self, sql: str, params: Any = ()) -> PgCursorWrapper:
        text = sql.strip()
        is_ignore = bool(self._INSERT_OR_IGNORE_RE.match(text))
        if is_ignore:
            text = self._INSERT_OR_IGNORE_RE.sub("INSERT INTO", text, count=1)
        pg_sql = text.replace("?", "%s")

        wants_id = bool(self._INSERT_RE.match(pg_sql)) and "RETURNING" not in pg_sql.upper()
        if is_ignore and "ON CONFLICT" not in pg_sql.upper():
            pg_sql = f"{pg_sql} ON CONFLICT DO NOTHING"
        if wants_id:
            pg_sql = f"{pg_sql} RETURNING id"

        cur = self._conn.cursor(row_factory=_compat_row_factory)
        cur.execute(pg_sql, params or ())
        last_id = None
        if wants_id:
            row = cur.fetchone()
            if row is not None:
                last_id = row[0]
        return PgCursorWrapper(cur, lastrowid=last_id)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _use_postgres(db_path: Path | None) -> bool:
    return db_path is None and bool(settings.database_url)


def get_connection(db_path: Path | None = None) -> Any:
    """DATABASE_URL bo'lsa PostgreSQL, aks holda SQLite ulanishini ochadi."""
    if _use_postgres(db_path):
        import psycopg

        raw = psycopg.connect(settings.database_url)
        with raw.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS hasharchi")
            cur.execute("SET search_path TO hasharchi")
        raw.commit()
        return PgConnectionAdapter(raw)

    target = db_path or settings.db_path
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[Any]:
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


def init_db(db_path: Path | None = None) -> None:
    """Ma'lumotlar bazasi sxemasini yaratadi va .env dagi bosh adminni ta'minlaydi."""
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    with db_session(db_path) as conn:
        if isinstance(conn, PgConnectionAdapter):
            for stmt in PG_SCHEMA_STATEMENTS:
                conn.execute(stmt)
        else:
            conn.executescript(SQLITE_SCHEMA_SQL)
            ev_cols = {row["name"] for row in conn.execute("PRAGMA table_info(events)").fetchall()}
            if "is_public" not in ev_cols:
                conn.execute("ALTER TABLE events ADD COLUMN is_public INTEGER NOT NULL DEFAULT 1")
            if "welcome_message" not in ev_cols:
                conn.execute("ALTER TABLE events ADD COLUMN welcome_message TEXT NOT NULL DEFAULT ''")
            u_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
            if "telegram_username" not in u_cols:
                conn.execute("ALTER TABLE users ADD COLUMN telegram_username TEXT NOT NULL DEFAULT ''")
        _ensure_root_admin(conn)
        if os.getenv("AUTO_SEED", "0") == "1":
            from app.seed import seed_sample_data

            seed_sample_data(conn)


def _ensure_root_admin(conn: Any) -> None:
    """Faqat .env da ko'rsatilgan birinchi bosh administratorni yaratadi."""
    admin_phone = normalize_phone(settings.admin_phone)
    existing = conn.execute("SELECT id FROM users WHERE phone = ?", (admin_phone,)).fetchone()
    if existing:
        conn.execute(
            "UPDATE users SET role = 'admin', is_verified = 1, is_blocked = 0, organizer_status = 'approved' WHERE id = ?",
            (existing["id"],),
        )
        return
    conn.execute(
        """
        INSERT INTO users (
            full_name, phone, password_hash, role, company_name, bio,
            is_public_profile, is_verified, is_blocked, organizer_status, created_at
        )
        VALUES (?, ?, ?, 'admin', 'Hasharchi Platform Admin', 'Tizim bosh administratori', 0, 1, 0, 'approved', ?)
        """,
        (settings.admin_name, admin_phone, hash_password(settings.admin_password), utc_now_iso()),
    )
