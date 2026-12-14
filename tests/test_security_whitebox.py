"""4-topshiriq: Oq quti (White-box), Qora quti (Black-box) va SQL-in'eksiya xavfsizlik testlari."""

from __future__ import annotations

import sqlite3

import pytest

from app.security import (
    decode_session_token,
    hash_password,
    normalize_phone,
    sanitize_spreadsheet_cell,
    sign_event_qr_token,
    validate_password_policy,
    verify_event_qr_token,
    verify_password,
)


# =============================================================================
# 1. QORA QUTI TESTLARI (Ekvivalent sinflar va chegaraviy qiymatlar — 10 ta TC)
# =============================================================================
@pytest.mark.parametrize(
    ("tc_id", "password", "expected"),
    [
        ("TC-01", "", "Parol uzunligi 8 dan 32 belgigacha bo'lishi kerak"),             # Bo'sh qiymat
        ("TC-02", "Ab12345", "Parol uzunligi 8 dan 32 belgigacha bo'lishi kerak"),      # Chegara: 7 belgi (<8)
        ("TC-03", "Ab123456", "OK"),                                                    # Chegara: 8 belgi (min)
        ("TC-04", "Hasharchi2026!", "OK"),                                              # To'g'ri sinf (o'rta)
        ("TC-05", "A" * 31 + "9", "OK"),                                                # Chegara: 32 belgi (max)
        ("TC-06", "A" * 32 + "9", "Parol uzunligi 8 dan 32 belgigacha bo'lishi kerak"), # Chegara: 33 belgi (>32)
        ("TC-07", "Hashar chi1", "Parolda bo'sh joy (probel) bo'lmasligi kerak"),       # Noto'g'ri sinf: probel
        ("TC-08", "HasharchiPass", "Parolda kamida bitta raqam bo'lishi kerak"),        # Noto'g'ri sinf: raqamsiz
        ("TC-09", "123456789", "Parolda kamida bitta harf bo'lishi kerak"),             # Noto'g'ri sinf: harfsiz
        ("TC-10", "ValidPass99", "OK"),                                                 # To'g'ri sinf
    ],
)
def test_blackbox_password_policy_equivalence_and_boundaries(tc_id: str, password: str, expected: str):
    assert validate_password_policy(password) == expected, f"{tc_id} muvaffaqiyatsiz tugadi"


# =============================================================================
# 2. OQ QUTI TESTLARI (100% tarmoq qamrovi — Branch Coverage)
# =============================================================================
def test_whitebox_verify_password_all_branches():
    hashed = hash_password("Secure2026!")
    assert verify_password("Secure2026!", hashed) is True          # Tarmoq 1: to'g'ri parol
    assert verify_password("WrongPass1!", hashed) is False         # Tarmoq 2: noto'g'ri parol
    assert verify_password("Secure2026!", "malformed_hash") is False  # Tarmoq 3: ValueError
    assert verify_password("Secure2026!", "md5$salt$digest") is False  # Tarmoq 4: noto'g'ri algoritm


def test_whitebox_qr_token_all_branches():
    token = sign_event_qr_token(42, nonce="abcd1234")
    assert verify_event_qr_token(token) == 42                      # Tarmoq 1: haqiqiy token
    assert verify_event_qr_token("BAD-FORMAT") is None             # Tarmoq 2: noto'g'ri format
    assert verify_event_qr_token("HSH-EVT-abc-1234-deadbeef") is None  # Tarmoq 3: int emas
    assert verify_event_qr_token(token[:-2] + "00") is None        # Tarmoq 4: imzo mos emas


def test_whitebox_spreadsheet_sanitizer_and_session():
    assert sanitize_spreadsheet_cell("=CMD|' /C calc'!A0").startswith("'")
    assert sanitize_spreadsheet_cell("+SUM(A1:A5)").startswith("'")
    assert sanitize_spreadsheet_cell(None) == ""
    assert sanitize_spreadsheet_cell("Sardor Toshqulov") == "Sardor Toshqulov"
    assert decode_session_token("") is None
    assert decode_session_token("invalid.token.value") is None


def test_whitebox_phone_normalization_paths():
    assert normalize_phone("907208292") == "+998907208292"
    assert normalize_phone("+998 90 720-82-92") == "+998907208292"
    with pytest.raises(ValueError):
        normalize_phone("")


# =============================================================================
# 3. XAVFSIZLIK: SQL-IN'EKSIYA ZAIFLIGI VA PARAMETRLI HIMOYA NAMUNASI
# =============================================================================
def test_sql_injection_vulnerable_vs_safe_query():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE users(phone TEXT, password TEXT)")
    db.execute("INSERT INTO users VALUES('+998901000001', 'AdminStrong!2026')")

    def login_vulnerable(phone: str, password: str) -> bool:
        sql = f"SELECT * FROM users WHERE phone='{phone}' AND password='{password}'"
        return db.execute(sql).fetchone() is not None

    def login_safe(phone: str, password: str) -> bool:
        sql = "SELECT * FROM users WHERE phone=? AND password=?"
        return db.execute(sql, (phone, password)).fetchone() is not None

    payload = "' OR '1'='1"
    assert login_vulnerable("+998901000001", payload) is True   # Zaif: hujum o'tdi!
    assert login_safe("+998901000001", payload) is False        # Xavfsiz: bloklandi!
