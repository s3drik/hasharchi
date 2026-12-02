"""Hasharchi tizimi uchun avtomatik birlik, integratsiya, chegaraviy va xavfsizlik testlari."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.bot import handle_telegram_update
from app.config import Settings
from app.database import db_session, init_db
from app.patterns import ExporterFactory, TelegramBotStrategy, dispatch_outbox
from app.security import normalize_phone, sanitize_spreadsheet_cell, sign_qr_payload, verify_qr_payload
from app.services import (
    BusinessError,
    PermissionDeniedError,
    apply_for_role,
    authenticate_user,
    cancel_application,
    create_event,
    create_news,
    create_plan,
    export_dataset,
    import_dataset,
    register_user,
    review_application,
    scan_qr_attendance,
    toggle_plan_task,
    verify_otp,
)
from app.web import app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Har bir test uchun alohida toza SQLite bazasi va yuklash papkasini sozlaydi."""
    db_file = tmp_path / "test_hasharchi.db"
    up_dir = tmp_path / "uploads"
    test_settings = Settings(db_path=db_file, upload_dir=up_dir)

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

    init_db(db_file, seed=True)
    return db_file


def test_phone_normalization_and_boundaries():
    assert normalize_phone("901234567") == "+998901234567"
    assert normalize_phone("+998 (90) 123-45-67") == "+998901234567"
    with pytest.raises(ValueError):
        normalize_phone("12345")
    with pytest.raises(ValueError):
        normalize_phone("+99890123456789")


def test_register_telegram_contact_and_otp_verification(isolated_env: Path):
    with db_session(isolated_env) as conn:
        reg = register_user(conn, "Dilshod Rahimov", "+998915551122", "Secret123")
        # Telegram botda kontakt ulanadi va pending OTP qaytadi
        bot_res = handle_telegram_update(
            conn,
            {"message": {"chat": {"id": 998877}, "contact": {"phone_number": "998915551122"}}},
        )
        assert reg["otp_code"] in bot_res["reply"]

        # Noto'g'ri kod rad etiladi
        with pytest.raises(BusinessError):
            verify_otp(conn, "+998915551122", "000000")

        # To'g'ri kod tasdiqlaydi
        user = verify_otp(conn, "+998915551122", reg["otp_code"])
        assert user["is_verified"] == 1
        auth = authenticate_user(conn, "+998915551122", "Secret123")
        assert auth["id"] == user["id"]


def test_login_lockout_after_five_failed_attempts(isolated_env: Path):
    with db_session(isolated_env) as conn:
        for i in range(4):
            with pytest.raises(BusinessError, match="noto'g'ri"):
                authenticate_user(conn, "+998901000003", f"wrong{i}")
        with pytest.raises(BusinessError, match="bloklandi"):
            authenticate_user(conn, "+998901000003", "wrong5")
        # Hatto to'g'ri parol ham blok muddatida kiritilmaydi
        with pytest.raises(BusinessError, match="vaqtincha bloklangan"):
            authenticate_user(conn, "+998901000003", "Vol12345!")


def test_role_capacity_waitlist_and_automatic_promotion(isolated_env: Path):
    with db_session(isolated_env) as conn:
        org = conn.execute("SELECT * FROM users WHERE role = 'organizer'").fetchone()
        v1 = register_user(conn, "Birinchi", "+998931110001", "Pass123!")
        verify_otp(conn, "+998931110001", v1["otp_code"])
        v2 = register_user(conn, "Ikkinchi", "+998931110002", "Pass123!")
        verify_otp(conn, "+998931110002", v2["otp_code"])

        eid = create_event(
            conn, org["id"], "Kichik hashar", "Ekologiya", "Chilonzor", "1-kv",
            "2026-12-28", "Sinov", shift_title="Smena-1", start_time="10:00", end_time="12:00",
            role_name="Yordamchi", capacity=1,
        )
        role_id = conn.execute(
            "SELECT r.id FROM roles r JOIN shifts s ON s.id = r.shift_id WHERE s.event_id = ?", (eid,)
        ).fetchone()["id"]

        res1 = apply_for_role(conn, v1["user_id"], role_id)
        assert res1["status"] == "pending"

        # 2-odam sig'im to'lgani uchun kutish ro'yxatiga tushadi
        res2 = apply_for_role(conn, v2["user_id"], role_id)
        assert res2["status"] == "waitlist"

        # 1-odam bekor qilsa, 2-odam avtomatik pending ga ko'tariladi
        cancel_application(conn, res1["id"], {"id": v1["user_id"], "role": "volunteer"})
        promoted = conn.execute("SELECT status FROM applications WHERE id = ?", (res2["id"],)).fetchone()
        assert promoted["status"] == "pending"


def test_time_overlap_and_boundary_touching_shifts(isolated_env: Path):
    with db_session(isolated_env) as conn:
        org = conn.execute("SELECT * FROM users WHERE role = 'organizer'").fetchone()
        vol = conn.execute("SELECT * FROM users WHERE phone = '+998901000004'").fetchone()

        e1 = create_event(conn, org["id"], "E1", "Ta'lim", "Yunusobod", "M1", "2026-12-30", "A",
                          start_time="09:00", end_time="13:00", capacity=5)
        e2 = create_event(conn, org["id"], "E2", "Ta'lim", "Yunusobod", "M2", "2026-12-30", "B",
                          start_time="12:00", end_time="15:00", capacity=5)
        e3 = create_event(conn, org["id"], "E3", "Ta'lim", "Yunusobod", "M3", "2026-12-30", "C",
                          start_time="13:00", end_time="16:00", capacity=5)

        r1 = conn.execute("SELECT r.id FROM roles r JOIN shifts s ON s.id = r.shift_id WHERE s.event_id = ?", (e1,)).fetchone()["id"]
        r2 = conn.execute("SELECT r.id FROM roles r JOIN shifts s ON s.id = r.shift_id WHERE s.event_id = ?", (e2,)).fetchone()["id"]
        r3 = conn.execute("SELECT r.id FROM roles r JOIN shifts s ON s.id = r.shift_id WHERE s.event_id = ?", (e3,)).fetchone()["id"]

        apply_for_role(conn, vol["id"], r1)
        # To'qnashuv (12:00 < 13:00) rad etilishi kerak
        with pytest.raises(BusinessError, match="Vaqt to'qnashuvi"):
            apply_for_role(conn, vol["id"], r2)
        # Chegara holati: 13:00 da boshlanadigan smena ruxsat etiladi
        ok = apply_for_role(conn, vol["id"], r3)
        assert ok["status"] == "pending"


def test_idor_protection_prevents_foreign_cancel_and_review(isolated_env: Path):
    with db_session(isolated_env) as conn:
        vol1 = dict(conn.execute("SELECT * FROM users WHERE phone = '+998901000003'").fetchone())
        vol2 = dict(conn.execute("SELECT * FROM users WHERE phone = '+998901000004'").fetchone())
        app_row = conn.execute("SELECT id FROM applications WHERE user_id = ?", (vol1["id"],)).fetchone()

        with pytest.raises(PermissionDeniedError):
            cancel_application(conn, app_row["id"], vol2)
        with pytest.raises(PermissionDeniedError):
            review_application(conn, app_row["id"], "approved", vol2)


def test_qr_signature_tampering_and_worked_hours(isolated_env: Path):
    with db_session(isolated_env) as conn:
        org = dict(conn.execute("SELECT * FROM users WHERE role = 'organizer'").fetchone())
        vol = dict(conn.execute("SELECT * FROM users WHERE phone = '+998901000003'").fetchone())
        eid = create_event(conn, org["id"], "QR Tadbir", "Ekologiya", "Chilonzor", "Bog'", "2026-12-27", "D", capacity=3)
        rid = conn.execute("SELECT r.id FROM roles r JOIN shifts s ON s.id = r.shift_id WHERE s.event_id = ?", (eid,)).fetchone()["id"]
        app_res = apply_for_role(conn, vol["id"], rid)
        rev = review_application(conn, app_res["id"], "approved", org)
        qr_tok = rev["qr_token"]

        assert verify_qr_payload(qr_tok) is not None
        assert verify_qr_payload(qr_tok + "x") is None

        # Check-out dan oldin check-in shart
        with pytest.raises(BusinessError, match="Check-in"):
            scan_qr_attendance(conn, qr_tok, "check_out", org, "2026-12-27T13:00:00+00:00")

        scan_qr_attendance(conn, qr_tok, "check_in", org, "2026-12-27T09:00:00+00:00")
        done = scan_qr_attendance(conn, qr_tok, "check_out", org, "2026-12-27T12:30:00+00:00")
        assert done["worked_hours"] == 3.5


def test_fault_tolerant_outbox_when_telegram_fails(isolated_env: Path):
    with db_session(isolated_env) as conn:
        org = dict(conn.execute("SELECT * FROM users WHERE role = 'organizer'").fetchone())
        vol = dict(conn.execute("SELECT * FROM users WHERE phone = '+998901000004'").fetchone())
        eid = create_event(conn, org["id"], "Chidamli", "Umumiy", "Chilonzor", "X", "2026-12-29", "Y", capacity=5)
        rid = conn.execute("SELECT r.id FROM roles r JOIN shifts s ON s.id = r.shift_id WHERE s.event_id = ?", (eid,)).fetchone()["id"]

        # Telegram transport har doim yiqilsa ham ariza saqlanadi
        res = apply_for_role(conn, vol["id"], rid)
        assert res["status"] == "pending"

        def failing_transport(_chat, _payload):
            raise ConnectionError("Telegram API uzildi")

        out = dispatch_outbox(conn, strategy=TelegramBotStrategy(token="fake", transport=failing_transport))
        assert out["queued_or_failed"] >= 1


def test_csv_formula_injection_and_exports(isolated_env: Path):
    assert sanitize_spreadsheet_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_spreadsheet_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_spreadsheet_cell("Normal matn") == "Normal matn"

    with db_session(isolated_env) as conn:
        for fmt, magic in [("xlsx", b"PK"), ("pdf", b"%PDF"), ("csv", b"ID"), ("json", b"{")]:
            data, _, fname = export_dataset(conn, "events", fmt)
            assert fname.endswith(f".{fmt}")
            assert magic in data[:50]
        with pytest.raises(ValueError):
            ExporterFactory.create("docx")


def test_excel_csv_json_import_and_news_plans(isolated_env: Path):
    wb = Workbook()
    ws = wb.active
    ws.append(["title", "category", "district", "address", "event_date", "description", "capacity"])
    ws.append(["Excel Import Hashar", "Ekologiya", "Yakkasaroy", "Shota Rustaveli 12", "2026-12-22", "Import test", 20])
    buf = io.BytesIO()
    wb.save(buf)

    with db_session(isolated_env) as conn:
        org = dict(conn.execute("SELECT * FROM users WHERE role = 'organizer'").fetchone())
        res = import_dataset(conn, "tadbirlar.xlsx", buf.getvalue(), "events", org["id"], "Dekabr jadvali")
        assert res["imported"] == 1
        assert res["errors"] == []

        csv_bytes = "title,plan_date,district,target_volunteers,tasks\nYangi Reja,2026-12-24,Chilonzor,30,1-band;2-band\n".encode("utf-8")
        res_p = import_dataset(conn, "rejalar.csv", csv_bytes, "plans", org["id"])
        assert res_p["imported"] == 1

        # Yangilik va Reja toggle
        nid = create_news(conn, org["id"], "Muhim xabar", "Qisqa", "To'liq matn")
        assert nid > 0
        pid = create_plan(conn, org["id"], "Tekshiruv", "2026-12-26", "Chilonzor", 10, "A\nB")
        toggle_plan_task(conn, pid, 0)
        plan_row = conn.execute("SELECT status FROM plans WHERE id = ?", (pid,)).fetchone()
        assert plan_row["status"] == "in_progress"


def test_telegram_bot_commands_and_web_routes(isolated_env: Path):
    with db_session(isolated_env) as conn:
        assert "Yaqin hasharlar" in handle_telegram_update(conn, {"message": {"chat": {"id": "100003"}, "text": "/events"}})["reply"]
        assert "kelish jadvalingiz" in handle_telegram_update(conn, {"message": {"chat": {"id": "100003"}, "text": "/my"}})["reply"]
        assert "soat" in handle_telegram_update(conn, {"message": {"chat": {"id": "100004"}, "text": "/hours"}})["reply"]
        assert "yangilik" in handle_telegram_update(conn, {"message": {"chat": {"id": "100003"}, "text": "/news"}})["reply"].lower()
        assert "plan" in handle_telegram_update(conn, {"message": {"chat": {"id": "100003"}, "text": "/plans"}})["reply"].lower()

    client = TestClient(app)
    for route in ["/", "/events/1", "/auth", "/news", "/plans", "/documents", "/health"]:
        resp = client.get(route)
        assert resp.status_code == 200
    assert client.get("/export/attendance/pdf").status_code == 200
