"""Ilova konfiguratsiyasi va .env faylini yuklash."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> None:
    """Standart kutubxona yordamida .env faylidagi o'zgaruvchilarni os.environ ga yuklaydi."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Ilova sozlamalari konteyneri."""

    db_path: Path = Path(os.getenv("HASHARCHI_DB", str(BASE_DIR / "hasharchi.db")))
    database_url: str = os.getenv("DATABASE_URL", "")
    upload_dir: Path = Path(os.getenv("HASHARCHI_UPLOADS", str(BASE_DIR / "uploads")))
    secret_key: str = os.getenv("HASHARCHI_SECRET", "hasharchi-prod-secret-change-me-2026")
    admin_name: str = os.getenv("ADMIN_NAME", "Bosh Administrator")
    admin_phone: str = os.getenv("ADMIN_PHONE", "+998901000001")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "AdminStrong!2026")
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_bot_username: str = os.getenv("TELEGRAM_BOT_USERNAME", "hasharchi_uz_bot")
    max_login_attempts: int = 5
    lockout_minutes: int = 15
    otp_ttl_minutes: int = 10


settings = Settings()
