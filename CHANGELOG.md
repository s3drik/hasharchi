# CHANGELOG — «Hasharchi» Platformasi

Barcha muhim o‘zgarishlar ushbu faylda Semantic Versioning (`MAJOR.MINOR.PATCH`) asosida qayd etiladi.

## [Unreleased]
- `app/security.py` ga `validate_password_policy()` qo‘shildi va 10 ta qora quti + oq quti testlari yozildi.

## [1.0.0] — 2026-12-05
### Qo‘shildi
- FastAPI + Jinja2 asosida 4 rolli veb-platforma (Admin, Tashkilotchi, Team Lead, Volontyor).
- 4 rolli Telegram Bot (`@hash_archibot`): 2-qadamli OTP, bo‘lim xabarlari, admin statistikasi.
- PBKDF2-HMAC-SHA256 (120 000 iteratsiya) parol xeshlash, 5 marta xato kirishda 15 daqiqa bloklash.
- Ixtiyoriy HMAC imzoli QR-kod va Team Lead 1-bosishda davomat jadvali.
- Excel/CSV/JSON/PDF eksport-import va CSV Formula Injection himoyasi.
- PostgreSQL (`psycopg`) + SQLite dual-database adapteri va Render.com deploy konfiguratsiyasi.
