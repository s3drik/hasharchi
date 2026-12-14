"""Xavfsizlik yordamchi funksiyalari: parol xeshlash, sessiya tokeni, QR imzo va CSV himoyasi."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings


PHONE_RE = re.compile(r"^\+998\d{9}$")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def normalize_phone(raw_phone: str) -> str:
    """Telefon raqamini +998XXXXXXXXX ko'rinishiga keltiradi va tekshiradi."""
    digits = re.sub(r"\D", "", raw_phone or "")
    if len(digits) == 9:
        digits = "998" + digits
    normalized = f"+{digits}" if digits else ""
    if not PHONE_RE.match(normalized):
        raise ValueError("Telefon raqami noto'g'ri. +998901234567 ko'rinishida kiriting.")
    return normalized


def validate_password_policy(password: str) -> str:
    """Parol kuchliligini tekshiradi (oq va qora quti testlari uchun aniq tarmoqlar)."""
    if not password or len(password) < 8 or len(password) > 32:
        return "Parol uzunligi 8 dan 32 belgigacha bo'lishi kerak"
    if any(ch.isspace() for ch in password):
        return "Parolda bo'sh joy (probel) bo'lmasligi kerak"
    if not any(ch.isdigit() for ch in password):
        return "Parolda kamida bitta raqam bo'lishi kerak"
    if not any(ch.isalpha() for ch in password):
        return "Parolda kamida bitta harf bo'lishi kerak"
    return "OK"


def hash_password(password: str) -> str:
    """Parolni tasodifiy tuz (salt) va PBKDF2-HMAC-SHA256 yordamida xeshlaydi."""
    if len(password) < 6:
        raise ValueError("Parol kamida 6 ta belgidan iborat bo'lishi kerak.")
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Kiritilgan parolni saqlangan PBKDF2 xeshi bilan vaqtga chidamli tarzda solishtiradi."""
    try:
        algo, salt, digest_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(candidate.hex(), digest_hex)


def generate_otp_code() -> str:
    """6 xonali kriptografik xavfsiz tasdiqlash kodi yaratadi."""
    return f"{secrets.randbelow(900000) + 100000}"


def generate_invite_code() -> str:
    """Tadbir uchun maxsus taklif havolasi kodi yaratadi."""
    return secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:10]


def create_session_token(user_id: int, role: str) -> str:
    """Foydalanuvchi ID va rolini HMAC imzoli sessiya tokeniga o'raydi."""
    serializer = URLSafeTimedSerializer(settings.secret_key, salt="hasharchi-session")
    return serializer.dumps({"uid": user_id, "role": role})


def decode_session_token(token: str, max_age_seconds: int = 86400 * 7) -> dict | None:
    """Imzoli sessiya tokenini tekshiradi va ochadi."""
    if not token:
        return None
    serializer = URLSafeTimedSerializer(settings.secret_key, salt="hasharchi-session")
    try:
        data = serializer.loads(token, max_age=max_age_seconds)
        if isinstance(data, dict) and "uid" in data and "role" in data:
            return data
    except (BadSignature, SignatureExpired):
        return None
    return None


def sign_event_qr_token(event_id: int, nonce: str = "") -> str:
    """Tadbir davomat punktiga tegishli HMAC imzoli QR token yaratadi."""
    salt = nonce or secrets.token_hex(4)
    payload = f"event:{event_id}:{salt}"
    sig = hmac.new(settings.secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:14]
    return f"HSH-EVT-{event_id}-{salt}-{sig}"


def verify_event_qr_token(token: str) -> int | None:
    """Tadbir QR tokenini tekshiradi va event_id qaytaradi."""
    parts = (token or "").strip().split("-")
    if len(parts) != 5 or parts[0] != "HSH" or parts[1] != "EVT":
        return None
    try:
        eid = int(parts[2])
    except ValueError:
        return None
    expected = sign_event_qr_token(eid, nonce=parts[3])
    if not hmac.compare_digest(token.strip(), expected):
        return None
    return eid


def sanitize_spreadsheet_cell(value: object) -> str:
    """Excel/CSV formula injection hujumidan himoya qilish uchun katak qiymatini tozalaydi."""
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def utc_now_iso() -> str:
    """Joriy UTC vaqtni ISO-8601 formatida qaytaradi."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_date_iso() -> str:
    """Joriy UTC sanani YYYY-MM-DD formatida qaytaradi."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def add_minutes_iso(minutes: int) -> str:
    """Hozirgi vaqtga daqiqa qo'shib ISO-8601 satrini qaytaradi."""
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")
