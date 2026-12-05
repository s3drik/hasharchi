"""Mavjud ma'lumotlarni o'chirmasdan (idempotent) namunaviy akkauntlar va tadbirlarni kirituvchi skript."""

from __future__ import annotations

import sqlite3

from app.database import db_session, init_db
from app.security import hash_password, sign_event_qr_token, utc_now_iso


def seed_sample_data(conn: sqlite3.Connection) -> None:
    """Faqat yo'q bo'lgan namunaviy yozuvlarni qo'shadi (mavjud bazani o'chirmaydi)."""
    now = utc_now_iso()

    def ensure_user(
        full_name: str,
        phone: str,
        password: str,
        role: str,
        *,
        company_name: str = "",
        bio: str = "",
        languages: str = "O'zbek, Ingliz",
        district: str = "Toshkent",
        skills: str = "",
        ext_certs: str = "",
        org_status: str = "none",
        tg_username: str = "",
        is_public: int = 1,
    ) -> int:
        row = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
        if row:
            return row["id"]
        cur = conn.execute(
            """
            INSERT INTO users (
                full_name, phone, password_hash, role, company_name, bio, languages, district,
                skills, external_certificates, is_public_profile, is_verified, is_blocked,
                organizer_status, telegram_username, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
            """,
            (
                full_name, phone, hash_password(password), role, company_name, bio, languages,
                district, skills, ext_certs, is_public, org_status, tg_username, now,
            ),
        )
        return cur.lastrowid

    # 1. Ustoz uchun tayyor Admin hisobi (@NNurbekjon Telegram bilan avtomatik ulanadi)
    ensure_user(
        "Nuritdinov Nurbek",
        "+998900000001",
        "Nurbek2026!",
        "admin",
        company_name="Hasharchi Platform Admin",
        bio="Tekshiruvchi administrator",
        org_status="approved",
        tg_username="NNurbekjon",
        is_public=0,
    )

    # 2. Tasdiqlangan va kutilayotgan tashkilotchilar
    org1_id = ensure_user(
        "Kamola Alimova",
        "+998901110001",
        "Org2026!",
        "organizer",
        company_name="IOI 2026 Tashkiliy Qo'mitasi",
        org_status="approved",
        is_public=0,
    )
    ensure_user(
        "Bekzod Umarov",
        "+998901110002",
        "Org2026!",
        "organizer",
        company_name="TATU Yoshlar Markazi",
        org_status="pending",
        is_public=0,
    )

    # 3. Volontyorlar
    v1_id = ensure_user(
        "Sardor Toshqulov",
        "+998902220001",
        "Vol2026!",
        "volunteer",
        bio="TATU 3-kurs talabasi, xalqaro tadbirlarda IT va registration bo'yicha faol volontyor.",
        languages="O'zbek, Ingliz C1, Rus",
        district="Toshkent",
        skills="Registration, Python, Koordinatsiya",
        ext_certs="Tashkent Digital Week 2025",
    )
    v2_id = ensure_user(
        "Aziza Karimova",
        "+998902220002",
        "Vol2026!",
        "volunteer",
        bio="Xalqaro tadbirlar tarjimoni va mehmonlar bilan ishlash koordinatori.",
        languages="O'zbek, Ingliz C1, Nemis",
        district="Toshkent",
        skills="Tarjima, Mehmonlarni kutib olish, Catering",
        ext_certs="Youth Forum Uzbekistan 2025",
    )
    v3_id = ensure_user(
        "Jasur Rahimov",
        "+998902220003",
        "Vol2026!",
        "volunteer",
        bio="Texnik qo'llab-quvvatlash va tarmoq sozlash bo'yicha volontyor.",
        languages="O'zbek, Rus, Ingliz B2",
        district="Samarqand",
        skills="Tarmoq, Linux, Texnik yordam",
    )

    # 4. Namunaviy tadbirlar (agar mavjud bo'lmasa)
    ev1 = conn.execute("SELECT id FROM events WHERE invite_code = 'ioi2026uz'").fetchone()
    if not ev1:
        cur = conn.execute(
            """
            INSERT INTO events (
                title, category, city, address, start_date, end_date, description,
                organizer_id, approval_status, invite_code, is_public, welcome_message,
                qr_enabled, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'approved', 'ioi2026uz', 1, ?, 1, 'active', ?)
            """,
            (
                "IOI 2026 Uzbekistan — Xalqaro Informatika Olimpiadasi",
                "Xalqaro olimpiada",
                "Toshkent",
                "CAEx Ko'rgazmalar Majmuasi",
                "2026-08-10",
                "2026-08-17",
                "Dunyo bo'ylab ishtirokchilarni kutib olish, ro'yxatga olish, oshxona va texnik qo'llab-quvvatlash volontyorlar dasturi.",
                org1_id,
                "Xush kelibsiz! Brifing 9-avgust soat 10:00 da CAEx asosiy zalida bo'lib o'tadi.",
                now,
            ),
        )
        ev1_id = cur.lastrowid
        conn.execute("UPDATE events SET qr_secret_token = ? WHERE id = ?", (sign_event_qr_token(ev1_id), ev1_id))

        d_reg = conn.execute(
            "INSERT INTO departments (event_id, name, location, capacity, lead_user_id, description) VALUES (?, 'Registration', 'Asosiy kirish', 20, ?, 'Ishtirokchilarni kutib olish va badge tarqatish')",
            (ev1_id, v1_id),
        ).lastrowid
        d_kit = conn.execute(
            "INSERT INTO departments (event_id, name, location, capacity, lead_user_id, description) VALUES (?, 'Oshxona', 'B-zal', 15, ?, 'Ovqatlanish va kofe-breyk tashkil etish')",
            (ev1_id, v2_id),
        ).lastrowid
        d_it = conn.execute(
            "INSERT INTO departments (event_id, name, location, capacity, description) VALUES (?, 'Texnik yordam', 'Kompyuter zali', 12, 'Ishchi stansiyalar va tarmoq nazorati')",
            (ev1_id,),
        ).lastrowid

        for uid, did, rlabel in [(v1_id, d_reg, "Registration Lead"), (v2_id, d_kit, "Oshxona Lead"), (v3_id, d_it, "Texnik volontyor")]:
            conn.execute(
                "INSERT OR IGNORE INTO enrollments (event_id, user_id, department_id, assigned_role, status, joined_via, created_at) VALUES (?, ?, ?, ?, 'joined', 'invite_link', ?)",
                (ev1_id, uid, did, rlabel, now),
            )

        conn.execute(
            """
            INSERT OR IGNORE INTO attendance_records (event_id, user_id, department_id, work_date, check_in_at, check_out_at, worked_hours, method, marked_by)
            VALUES (?, ?, ?, '2026-08-10', '2026-08-10T08:30:00+00:00', '2026-08-10T16:30:00+00:00', 8.0, 'qr_volunteer', ?)
            """,
            (ev1_id, v1_id, d_reg, v1_id),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO attendance_records (event_id, user_id, department_id, work_date, check_in_at, check_out_at, worked_hours, method, marked_by)
            VALUES (?, ?, ?, '2026-08-10', '2026-08-10T09:00:00+00:00', '2026-08-10T15:00:00+00:00', 6.0, 'lead_tick', ?)
            """,
            (ev1_id, v2_id, d_kit, org1_id),
        )
        conn.execute(
            "INSERT INTO event_plans (event_id, title, due_date, department_name, is_done, created_by, created_at) VALUES (?, 'Badge va QR punktlarni tayyorlash', '2026-08-08', 'Registration', 1, ?, ?)",
            (ev1_id, org1_id, now),
        )
        conn.execute(
            "INSERT INTO event_plans (event_id, title, due_date, department_name, is_done, created_by, created_at) VALUES (?, 'Tushlik jadvalini tasdiqlash', '2026-08-09', 'Oshxona', 0, ?, ?)",
            (ev1_id, org1_id, now),
        )
        conn.execute(
            "INSERT INTO event_messages (event_id, department_id, sender_id, body, created_at) VALUES (?, NULL, ?, 'Barcha bo''lim rahbarlari soat 08:00 da asosiy zalda yig''ilsin.', ?)",
            (ev1_id, org1_id, now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO certificates (event_id, user_id, cert_code, title, hours_completed, rating, review_text, issued_by, issued_at)
            VALUES (?, ?, 'CERT-IOI2026-001', 'IOI 2026 Registration Lead Sertifikati', 8.0, 5, 'Mas''uliyatli va tezkor jamoa boshqaruvchisi!', ?, ?)
            """,
            (ev1_id, v1_id, org1_id, now),
        )

    ev2 = conn.execute("SELECT id FROM events WHERE invite_code = 'tatuit26'").fetchone()
    if not ev2:
        conn.execute(
            """
            INSERT INTO events (
                title, category, city, address, start_date, end_date, description,
                organizer_id, approval_status, invite_code, is_public, welcome_message,
                qr_enabled, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'approved', 'tatuit26', 1, '', 0, 'active', ?)
            """,
            (
                "TATU IT Forum va Hakaton 2026",
                "Forum / IT",
                "Toshkent",
                "Amir Temur shoh ko'chasi, 108-uy, TATU",
                "2026-12-20",
                "2026-12-21",
                "Talabalar o'rtasida dasturiy injiniring hakatoni va ochiq ma'ruzalar uchun volontyorlar jamoasi.",
                org1_id,
                now,
            ),
        )

    ev3 = conn.execute("SELECT id FROM events WHERE invite_code = 'tdw2025'").fetchone()
    if not ev3:
        ev3_id = conn.execute(
            """
            INSERT INTO events (
                title, category, city, address, start_date, end_date, description,
                organizer_id, approval_status, invite_code, is_public, welcome_message,
                qr_enabled, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'approved', 'tdw2025', 1, '', 0, 'completed', ?)
            """,
            (
                "Tashkent Digital Week 2025 — Yakunlangan ko'rgazma",
                "Xalqaro ko'rgazma",
                "Toshkent",
                "O'zekspomarkaz",
                "2025-10-15",
                "2025-10-17",
                "IT va raqamli texnologiyalar haftaligi. Tadbir muvaffaqiyatli yakunlangan va sertifikatlar tarqatilgan.",
                org1_id,
                now,
            ),
        ).lastrowid
        d_guest = conn.execute(
            "INSERT INTO departments (event_id, name, location, capacity, lead_user_id, description) VALUES (?, 'Mehmonlarni kutib olish', '1-pavilon', 20, ?, 'Xalqaro spikerlar va delegatsiyalarni kuzatish')",
            (ev3_id, v2_id),
        ).lastrowid
        for uid, rlabel in [(v1_id, "IT koordinator"), (v2_id, "Bo'lim boshqaruvchisi")]:
            conn.execute(
                "INSERT OR IGNORE INTO enrollments (event_id, user_id, department_id, assigned_role, status, joined_via, created_at) VALUES (?, ?, ?, ?, 'joined', 'invite_link', ?)",
                (ev3_id, uid, d_guest, rlabel, now),
            )
        conn.execute(
            "INSERT OR IGNORE INTO attendance_records (event_id, user_id, department_id, work_date, check_in_at, check_out_at, worked_hours, method, marked_by) VALUES (?, ?, ?, '2025-10-15', '2025-10-15T09:00:00+00:00', '2025-10-15T17:00:00+00:00', 8.0, 'lead_tick', ?)",
            (ev3_id, v1_id, d_guest, org1_id),
        )
        conn.execute(
            "INSERT OR IGNORE INTO attendance_records (event_id, user_id, department_id, work_date, check_in_at, check_out_at, worked_hours, method, marked_by) VALUES (?, ?, ?, '2025-10-15', '2025-10-15T08:30:00+00:00', '2025-10-15T17:30:00+00:00', 9.0, 'lead_tick', ?)",
            (ev3_id, v2_id, d_guest, org1_id),
        )
        conn.execute(
            "INSERT OR IGNORE INTO certificates (event_id, user_id, cert_code, title, hours_completed, rating, review_text, issued_by, issued_at) VALUES (?, ?, 'CERT-TDW2025-001', 'Tashkent Digital Week 2025 Sertifikati', 8.0, 5, 'Texnik jarayonlarda yuqori saviyada yordam berdi.', ?, ?)",
            (ev3_id, v1_id, org1_id, now),
        )
        conn.execute(
            "INSERT OR IGNORE INTO certificates (event_id, user_id, cert_code, title, hours_completed, rating, review_text, issued_by, issued_at) VALUES (?, ?, 'CERT-TDW2025-002', 'Eng yaxshi bo''lim rahbari', 9.0, 5, 'Delegatsiyalar bilan mukammal ishladi!', ?, ?)",
            (ev3_id, v2_id, org1_id, now),
        )


if __name__ == "__main__":
    init_db()
    with db_session() as conn:
        seed_sample_data(conn)
    print("Namunaviy ma'lumotlar muvaffaqiyatli qo'shildi (mavjud yozuvlar saqlandi).")
