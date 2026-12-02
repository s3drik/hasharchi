"""Ilova konfiguratsiyasi va asosiy sozlamalar."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """Ilova sozlamalari konteyneri."""

    db_path: Path = Path(os.getenv("HASHARCHI_DB", str(BASE_DIR / "hasharchi.db")))
    upload_dir: Path = Path(os.getenv("HASHARCHI_UPLOADS", str(BASE_DIR / "uploads")))
    secret_key: str = os.getenv("HASHARCHI_SECRET", "hasharchi-dev-secret-key-2026-tatu")
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_bot_username: str = os.getenv("TELEGRAM_BOT_USERNAME", "hasharchi_uz_bot")
    max_login_attempts: int = 5
    lockout_minutes: int = 15
    otp_ttl_minutes: int = 10


settings = Settings()
