# Hasharchi — Ko'ngillilar va tadbirlarni muvofiqlashtirish platformasi

**Fan:** Dasturiy injiniringga kirish (TATU)  
**Muallif:** Sardor Toshqulov (316-24)  
**Tekshiruvchi:** Nuritdinov Nurbek  

## Asosiy imkoniyatlar
- **Veb-ilova (FastAPI + Jinja2 + SQLite):** Tadbirlar qidirish/filtrlash, smena va rollarga yozilish, vaqt to'qnashuvi va sig'im nazorati, kutish ro'yxati (waitlist).
- **Telegram bot integratsiyasi:** Telefon raqamini ulash va 6 xonali OTP kod orqali tasdiqlash, `/events`, `/my` (kelish vaqti va manzil), `/hours`, `/news`, `/plans` buyruqlari hamda xatoga chidamli `notification_outbox` navbati.
- **QR-kodli davomat:** Tasdiqlangan ko'ngillilar uchun HMAC imzoli QR-chipta, keldi-ketdi (check-in/check-out) skaneri va avtomatik soat hisoblash.
- **Yangiliklar va Planlar sahifalari:** Yaqin tadbirlar e'lonlari, tayyorgarlik rejalari va bajarilish foizi nazorati.
- **Hujjatlar va Jadvallar (Import/Eksport):** Excel (`.xlsx`), `.csv`, `.json` formatlaridan import qilish hamda `.xlsx`, `.csv`, `.json`, `.pdf` formatlarida hisobot eksport qilish (Factory Method).

## Ishga tushirish
```bash
source .venv/bin/activate
uvicorn app.web:app --reload
# Telegram bot (ixtiyoriy, TELEGRAM_BOT_TOKEN bilan):
python -m app.bot
```

## Testlarni ishga tushirish
```bash
.venv/bin/pytest -v
```
