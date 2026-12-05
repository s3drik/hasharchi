"""Hasharchi tizimi uchun keng qamrovli pytest birlik, integratsiya, chegaraviy va xavfsizlik testlari."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.bot import handle_telegram_update
from app.config import Settings
from app.database import db_session, init_db
from app.patterns import ExporterFactory, TelegramBotStrategy, dispatch_outbox
from app.security import normalize_phone, sanitize_spreadsheet_cell
from app.services import (
    BusinessError,
    PermissionDeniedError,
    add_event_plan,
    admin_review_event,
    admin_review_organizer,
    assign_member_to_department,
    authenticate_user,
    create_department,
    create_event,
    create_sub_admin,
    export_event_table,
    get_volunteer_public_profile,
    import_event_table,
    issue_certificate,
    join_by_invite_code,
    lead_tick_attendance,
    register_organizer,
    register_volunteer,
    send_event_message,
    toggle_event_plan,
    toggle_event_qr,
    toggle_event_visibility,
    update_event_welcome_message,
    list_public_events,
    verify_otp,
    volunteer_qr_checkin,
)
from app.web import app


@pytest.fixture()
def env_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Har bir test uchun alohida toza SQLite bazasi va yuklash papkasi."""
    db_file = tmp_path / "test_hasharchi.db"
    up_dir = tmp_path / "uploads"
    test_settings = Settings(
        db_path=db_file,
        upload_dir=up_dir,
        admin_name="Root Admin",
        admin_phone="+998901000001",
        admin_password="AdminStrong!2026",
    )

    import app.config
    import app.database
    import app.security
    import app.services
    import app.web

    monkeypatch.setattr(app.config, "settings", test_settings)
    monkeypatch.setattr(app.database, "settings", test_settings)
    monkeypatch.setattr(app.security, "settings", test_settings)
    monkeypatch.setattr(app.services, "settings", test_settings)
    monkeypatch.setattr(app.web, "settings", test_settings)

    init_db(db_file)
    return db_file


def _make_verified_volunteer(conn, name: str, phone: str, password: str = "VolPass123") -> dict:
    reg = register_volunteer(conn, name, phone, password)
    return verify_otp(conn, phone, reg["otp_code"])


def test_phone_normalization_and_boundaries():
    assert normalize_phone("901234567") == "+998901234567"
    assert normalize_phone("+998 (90) 123-45-67") == "+998901234567"
    with pytest.raises(ValueError):
        normalize_phone("12345")
    with pytest.raises(ValueError):
        normalize_phone("+99890123456789")


def test_env_root_admin_and_subadmin_creation_restriction(env_db: Path):
    with db_session(env_db) as conn:
        root_admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        assert root_admin["role"] == "admin"

        vol = _make_verified_volunteer(conn, "Oddiy Volontyor", "+998902223344")
        with pytest.raises(PermissionDeniedError):
            create_sub_admin(conn, vol, "Yolg'on Admin", "+998903334455", "Secret123")

        sub_id = create_sub_admin(conn, root_admin, "Ikkinchi Admin", "+998903334455", "Secret123")
        sub_admin = authenticate_user(conn, "+998903334455", "Secret123")
        assert sub_admin["id"] == sub_id and sub_admin["role"] == "admin"


def test_two_step_volunteer_registration_with_telegram_otp(env_db: Path):
    with db_session(env_db) as conn:
        reg = register_volunteer(conn, "Sardor Toshqulov", "+998915551122", "Secret123")
        bot_res = handle_telegram_update(
            conn,
            {"message": {"chat": {"id": 887766}, "contact": {"phone_number": "998915551122"}}},
        )
        assert reg["otp_code"] in bot_res["reply"]
        with pytest.raises(BusinessError):
            verify_otp(conn, "+998915551122", "000000")
        user = verify_otp(conn, "+998915551122", reg["otp_code"])
        assert user["is_verified"] == 1


def test_login_lockout_after_five_failed_attempts(env_db: Path):
    with db_session(env_db) as conn:
        _make_verified_volunteer(conn, "Sinov Volontyor", "+998901112233", "GoodPass1")
        for i in range(4):
            with pytest.raises(BusinessError, match="noto'g'ri"):
                authenticate_user(conn, "+998901112233", f"bad{i}")
        with pytest.raises(BusinessError, match="bloklandi"):
            authenticate_user(conn, "+998901112233", "bad5")
        with pytest.raises(BusinessError, match="vaqtincha bloklangan"):
            authenticate_user(conn, "+998901112233", "GoodPass1")


def test_organizer_approval_and_event_approval_workflow(env_db: Path):
    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        reg = register_organizer(
            conn, "Kamola Alimova", "IOI 2026 Tashkiliy Qo'mitasi", "+998904445566",
            "OrgPass123", "guvohnoma.pdf", b"%PDF-1.4 fake-doc",
        )
        org = verify_otp(conn, "+998904445566", reg["otp_code"])
        assert org["organizer_status"] == "pending"

        # Tasdiqlanmagan tashkilotchi tadbir yarata olmaydi
        with pytest.raises(PermissionDeniedError):
            create_event(conn, org, "IOI 2026", "Xalqaro", "Toshkent", "CAEx", "2026-08-10", "2026-08-17", "Olimpiada")

        # Admin tasdiqlaydi
        admin_review_organizer(conn, admin, org["id"], "approved")
        org = dict(conn.execute("SELECT * FROM users WHERE id = ?", (org["id"],)).fetchone())

        ev = create_event(conn, org, "IOI 2026 Uzbekistan", "Xalqaro olimpiada", "Toshkent", "CAEx", "2026-08-10", "2026-08-17", "Volontyorlar dasturi")
        assert ev["approval_status"] == "pending"

        # Admin tadbirni tasdiqlagach ommaga ochiladi
        admin_review_event(conn, admin, ev["id"], "approved")
        ev_row = conn.execute("SELECT approval_status FROM events WHERE id = ?", (ev["id"],)).fetchone()
        assert ev_row["approval_status"] == "approved"


def test_invite_link_departments_lead_tick_and_optional_qr(env_db: Path):
    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        ev = create_event(conn, admin, "IOI 2026", "Olimpiada", "Toshkent", "CAEx", "2026-08-10", "2026-08-17", "Dastur", qr_enabled=False)

        v_lead = _make_verified_volunteer(conn, "Aziz Lead", "+998905550001")
        v_worker = _make_verified_volunteer(conn, "Madina Volontyor", "+998905550002")
        v_outsider = _make_verified_volunteer(conn, "Begona", "+998905550003")

        # Maxsus taklif havolasi orqali tadbirga qo'shilish
        joined = join_by_invite_code(conn, ev["invite_code"], v_worker["id"])
        assert joined["enrollment"]["joined_via"] == "invite_link"
        join_by_invite_code(conn, ev["invite_code"], v_lead["id"])
        join_by_invite_code(conn, ev["invite_code"], v_outsider["id"])

        dept_id = create_department(conn, ev["id"], admin, "Oshxona", "B-zal", 10, "Ovqatlanish")
        assign_member_to_department(conn, ev["id"], admin, v_lead["id"], dept_id, "Bo'lim boshqaruvchisi", make_lead=True)
        assign_member_to_department(conn, ev["id"], admin, v_worker["id"], dept_id, "Koordinator", make_lead=False)

        # QR o'chirilgan paytda volontyor QR skanerlasa rad etiladi
        with pytest.raises(BusinessError, match="yoqilmagan"):
            volunteer_qr_checkin(conn, ev["id"], v_worker, "HSH-EVT-1-x-y", "check_in")

        # Begona foydalanuvchi boshqa bo'lim davomatini belgilay olmaydi (IDOR himoyasi)
        with pytest.raises(PermissionDeniedError):
            lead_tick_attendance(conn, ev["id"], v_outsider, v_worker["id"], "check_in", "2026-08-10", "2026-08-10T09:00:00+00:00")

        # Bo'lim ish boshqaruvchisi (Lead) jadvalda keldi-kettini belgilaydi
        lead_tick_attendance(conn, ev["id"], v_lead, v_worker["id"], "check_in", "2026-08-10", "2026-08-10T09:00:00+00:00")
        done = lead_tick_attendance(conn, ev["id"], v_lead, v_worker["id"], "check_out", "2026-08-10", "2026-08-10T14:30:00+00:00")
        assert done["worked_hours"] == 5.5
        assert done["method"] == "lead_tick"

        # Endi QR yoqiladi va volontyor o'zi skanerlaydi
        qr_token = toggle_event_qr(conn, ev["id"], admin, True)
        with pytest.raises(BusinessError, match="mos emas"):
            volunteer_qr_checkin(conn, ev["id"], v_worker, qr_token + "bad", "check_in", "2026-08-11")
        volunteer_qr_checkin(conn, ev["id"], v_worker, qr_token, "check_in", "2026-08-11", "2026-08-11T08:00:00+00:00")
        qr_out = volunteer_qr_checkin(conn, ev["id"], v_worker, qr_token, "check_out", "2026-08-11", "2026-08-11T12:00:00+00:00")
        assert qr_out["worked_hours"] == 4.0
        assert qr_out["method"] == "qr_volunteer"


def test_certificates_reviews_and_volunteer_public_profile(env_db: Path):
    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        ev = create_event(conn, admin, "Tech Forum 2026", "Forum", "Toshkent", "Hilton", "2026-09-01", "2026-09-02", "Forum")
        vol = _make_verified_volunteer(conn, "Jasur Karimov", "+998906667788")
        join_by_invite_code(conn, ev["invite_code"], vol["id"])
        lead_tick_attendance(conn, ev["id"], admin, vol["id"], "check_in", "2026-09-01", "2026-09-01T09:00:00+00:00")
        lead_tick_attendance(conn, ev["id"], admin, vol["id"], "check_out", "2026-09-01", "2026-09-01T15:00:00+00:00")

        cert = issue_certificate(conn, ev["id"], admin, vol["id"], "Eng faol koordinator", 5, "Ajoyib tashkilotchilik ko'rsatdi!")
        assert cert["hours_completed"] == 6.0

        pub = get_volunteer_public_profile(conn, vol["id"])
        assert pub["total_hours"] == 6.0
        assert len(pub["certificates"]) == 1
        assert pub["certificates"][0]["review_text"] == "Ajoyib tashkilotchilik ko'rsatdi!"


def test_department_exports_imports_plans_and_csv_security(env_db: Path):
    assert sanitize_spreadsheet_cell("=CMD|calc") == "'=CMD|calc"
    assert sanitize_spreadsheet_cell("+1+2") == "'+1+2"

    wb = Workbook()
    ws = wb.active
    ws.append(["name", "location", "capacity", "description"])
    ws.append(["IT Yordam", "3-zal", "8", "Kompyuterlar nazorati"])
    buf = io.BytesIO()
    wb.save(buf)

    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        ev = create_event(conn, admin, "Import Event", "IT", "Toshkent", "TATU", "2026-10-01", "2026-10-02", "Test")
        res = import_event_table(conn, ev["id"], admin, "bolimlar.xlsx", buf.getvalue(), "departments", "Bo'limlar")
        assert res["imported"] == 1

        pid = add_event_plan(conn, ev["id"], admin, "Sertifikat chop etish", "2026-09-30", "IT Yordam")
        toggle_event_plan(conn, ev["id"], pid, admin)
        assert conn.execute("SELECT is_done FROM event_plans WHERE id = ?", (pid,)).fetchone()["is_done"] == 1

        for fmt, magic in [("xlsx", b"PK"), ("pdf", b"%PDF"), ("csv", b"Volontyor"), ("json", b"{")]:
            data, _, fname = export_event_table(conn, ev["id"], "attendance", fmt)
            assert fname.endswith(f".{fmt}")
            assert magic in data[:60]
        with pytest.raises(ValueError):
            ExporterFactory.create("xml")


def test_fault_tolerant_outbox_and_telegram_bot(env_db: Path):
    with db_session(env_db) as conn:
        reg = register_volunteer(conn, "Bot User", "+998907778899", "Secret123")
        verify_otp(conn, "+998907778899", reg["otp_code"])
        handle_telegram_update(conn, {"message": {"chat": {"id": 554433}, "contact": {"phone_number": "998907778899"}}})

        def broken(_chat, _payload):
            raise ConnectionError("Telegram uzildi")

        out = dispatch_outbox(conn, strategy=TelegramBotStrategy(token="x", transport=broken))
        assert out["queued_or_failed"] >= 1
        assert "Buyruqlar" in handle_telegram_update(conn, {"message": {"chat": {"id": 554433}, "text": "/start"}})["reply"]
        assert "soat" in handle_telegram_update(conn, {"message": {"chat": {"id": 554433}, "text": "/hours"}})["reply"]


def test_distinct_role_web_routes(env_db: Path):
    with TestClient(app) as client:
        for route in ["/", "/events", "/volunteers", "/login", "/register", "/organizer/register", "/verify-otp", "/health"]:
            assert client.get(route).status_code == 200

        # Admin .env orqali kiradi va /admin ochiladi
        login_res = client.post("/login", data={"phone": "+998901000001", "password": "AdminStrong!2026"}, follow_redirects=False)
        assert login_res.status_code == 303
        assert login_res.headers["location"].startswith("/admin")
        assert client.get("/admin").status_code == 200


def test_event_public_and_private_visibility(env_db: Path):
    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        priv = create_event(conn, admin, "Yopiq tadbir", "Ichki", "Toshkent", "Ofis", "2026-11-01", "2026-11-02", "Faqat link", is_public=False)
        pub = create_event(conn, admin, "Ochiq tadbir", "Forum", "Toshkent", "Markaz", "2026-11-05", "2026-11-06", "Hammaga", is_public=True)

        public_ids = [e["id"] for e in list_public_events(conn)]
        assert pub["id"] in public_ids
        assert priv["id"] not in public_ids

        # Yopiq tadbirga taklif havolasi orqali qo'shilish mumkin
        vol = _make_verified_volunteer(conn, "Taklifli Volontyor", "+998908889900")
        joined = join_by_invite_code(conn, priv["invite_code"], vol["id"])
        assert joined["event"]["id"] == priv["id"]

        # Asoschi tadbirni ochiq qilsa ommaviy ro'yxatga chiqadi
        toggle_event_visibility(conn, priv["id"], admin, True)
        assert priv["id"] in [e["id"] for e in list_public_events(conn)]


def test_welcome_message_and_department_broadcast_permissions(env_db: Path):
    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        ev = create_event(
            conn, admin, "Broadcast Event", "Forum", "Toshkent", "Zal", "2026-11-10", "2026-11-12", "D",
            welcome_message="Assalomu alaykum! 08:30 da B-eshikda yig'ilamiz.",
        )
        lead_a = _make_verified_volunteer(conn, "Lead A", "+998909000001")
        vol_a = _make_verified_volunteer(conn, "Vol A", "+998909000002")
        vol_b = _make_verified_volunteer(conn, "Vol B", "+998909000003")

        join_by_invite_code(conn, ev["invite_code"], lead_a["id"])
        join_by_invite_code(conn, ev["invite_code"], vol_a["id"])
        join_by_invite_code(conn, ev["invite_code"], vol_b["id"])

        # Qabul qilinganda default welcome_message outboxga tushganini tekshirish
        outbox_msgs = [r["message"] for r in conn.execute("SELECT message FROM notification_outbox WHERE user_id = ?", (vol_a["id"],)).fetchall()]
        assert any("08:30 da B-eshikda yig'ilamiz" in m for m in outbox_msgs)

        dept_a = create_department(conn, ev["id"], admin, "Registration", "Kirish", 10)
        dept_b = create_department(conn, ev["id"], admin, "Oshxona", "B-zal", 10)
        assign_member_to_department(conn, ev["id"], admin, lead_a["id"], dept_a, "Lead", make_lead=True)
        assign_member_to_department(conn, ev["id"], admin, vol_a["id"], dept_a, "Volontyor")
        assign_member_to_department(conn, ev["id"], admin, vol_b["id"], dept_b, "Volontyor")

        # Lead A faqat o'z bo'limiga yubora oladi
        res_lead = send_event_message(conn, ev["id"], lead_a, "10 daqiqadan keyin brifing!", department_id=dept_a)
        assert res_lead["recipient_count"] == 2

        # Lead A boshqa bo'limga yoki butun tadbirga yubora olmaydi
        with pytest.raises(PermissionDeniedError):
            send_event_message(conn, ev["id"], lead_a, "Begona bo'lim", department_id=dept_b)
        with pytest.raises(PermissionDeniedError):
            send_event_message(conn, ev["id"], lead_a, "Butun tadbir", department_id=None)

        # Tadbir asoschisi butun tadbirga yubora oladi
        res_all = send_event_message(conn, ev["id"], admin, "Barchaga rahmat!", department_id=None)
        assert res_all["recipient_count"] == 3

        update_event_welcome_message(conn, ev["id"], admin, "Yangilangan xabar")
        assert conn.execute("SELECT welcome_message FROM events WHERE id = ?", (ev["id"],)).fetchone()["welcome_message"] == "Yangilangan xabar"


def test_admin_telegram_bot_menu_stats_and_quick_approve(env_db: Path):
    with db_session(env_db) as conn:
        # Admin kontaktini ulaydi -> ADMIN_KEYBOARD qaytadi
        link_res = handle_telegram_update(
            conn,
            {"message": {"chat": {"id": 111000}, "contact": {"phone_number": "+998901000001"}}},
        )
        assert "Administrator" in link_res["reply"]
        assert any("Statistika" in btn["text"] for row in link_res["keyboard"]["keyboard"] for btn in row)

        oreg = register_organizer(conn, "Org Test", "Test Org", "+998909998877", "OrgPass1")
        verify_otp(conn, "+998909998877", oreg["otp_code"])

        stats_res = handle_telegram_update(conn, {"message": {"chat": {"id": 111000}, "text": "📊 Statistika"}})
        assert "HASHARCHI ADMIN STATISTIKASI" in stats_res["reply"]

        pend_res = handle_telegram_update(conn, {"message": {"chat": {"id": 111000}, "text": "⏳ Kutilayotgan so'rovlar"}})
        assert f"/approve_org_{oreg['user_id']}" in pend_res["reply"]

        app_res = handle_telegram_update(conn, {"message": {"chat": {"id": 111000}, "text": f"/approve_org_{oreg['user_id']}"}})
        assert "approved" in app_res["reply"]
        status = conn.execute("SELECT organizer_status FROM users WHERE id = ?", (oreg["user_id"],)).fetchone()["organizer_status"]
        assert status == "approved"


def test_organizer_and_team_lead_telegram_bot_menus(env_db: Path):
    with db_session(env_db) as conn:
        admin = authenticate_user(conn, "+998901000001", "AdminStrong!2026")
        oreg = register_organizer(conn, "Org Lead", "Forum UZ", "+998908887766", "OrgPass1")
        org = verify_otp(conn, "+998908887766", oreg["otp_code"])
        admin_review_organizer(conn, admin, org["id"], "approved")
        org = dict(conn.execute("SELECT * FROM users WHERE id = ?", (org["id"],)).fetchone())

        ev = create_event(conn, org, "Forum 2026", "Forum", "Toshkent", "Zal", "2026-12-10", "2026-12-11", "D")
        admin_review_event(conn, admin, ev["id"], "approved")

        # Tashkilotchi botga ulanadi -> ORGANIZER_KEYBOARD
        org_link = handle_telegram_update(conn, {"message": {"chat": {"id": 222000}, "contact": {"phone_number": "+998908887766"}}})
        assert any("Mening tadbirlarim" in b["text"] for r in org_link["keyboard"]["keyboard"] for b in r)
        ev_list = handle_telegram_update(conn, {"message": {"chat": {"id": 222000}, "text": "📋 Mening tadbirlarim"}})
        assert "Forum 2026" in ev_list["reply"]

        # Team Lead va Volontyor
        lead = _make_verified_volunteer(conn, "Lead Ali", "+998908880001")
        vol = _make_verified_volunteer(conn, "Vol Vali", "+998908880002")
        join_by_invite_code(conn, ev["invite_code"], lead["id"])
        join_by_invite_code(conn, ev["invite_code"], vol["id"])
        did = create_department(conn, ev["id"], org, "Oshxona", "B-zal", 10)
        assign_member_to_department(conn, ev["id"], org, lead["id"], did, "Lead", make_lead=True)
        assign_member_to_department(conn, ev["id"], org, vol["id"], did, "Volontyor")

        # Tashkilotchi botdan broadcast yuboradi
        bc = handle_telegram_update(conn, {"message": {"chat": {"id": 222000}, "text": f"/send_{ev['id']} Ertalab 08:00 da!"}})
        assert "2 nafar" in bc["reply"]

        # Team Lead botga ulanadi -> LEAD_KEYBOARD, bo'limni ko'radi, /in_ belgilaydi, /dept_send_ yuboradi
        lead_link = handle_telegram_update(conn, {"message": {"chat": {"id": 333000}, "contact": {"phone_number": "+998908880001"}}})
        assert any("Mening bo'limim" in b["text"] for r in lead_link["keyboard"]["keyboard"] for b in r)
        my_dept = handle_telegram_update(conn, {"message": {"chat": {"id": 333000}, "text": "📌 Mening bo'limim"}})
        assert "Oshxona" in my_dept["reply"] and "Vol Vali" in my_dept["reply"]
        tick_in = handle_telegram_update(conn, {"message": {"chat": {"id": 333000}, "text": f"/in_{ev['id']}_{vol['id']}"}})
        assert "check_in" in tick_in["reply"]
        dept_bc = handle_telegram_update(conn, {"message": {"chat": {"id": 333000}, "text": f"/dept_send_{did} Brifing!"}})
        assert "Oshxona" in dept_bc["reply"]
