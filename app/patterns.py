"""Dizayn patternlari: Observer, Strategy va Factory Method."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from abc import ABC, abstractmethod
from typing import Any, Callable

import httpx
from openpyxl import Workbook, load_workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import settings
from app.security import sanitize_spreadsheet_cell, utc_now_iso


# =============================================================================
# 1. OBSERVER PATTERNI — Hodisalar shinasi (EventBus)
# =============================================================================

class Observer(ABC):
    """Tizimdagi biznes hodisalarni kuzatuvchi interfeys."""

    @abstractmethod
    def update(self, event_name: str, payload: dict[str, Any], conn: sqlite3.Connection) -> None:
        """Hodisa yuz berganda avtomatik chaqiriladi."""


class EventBus:
    """Kuzatuvchilarni ro'yxatga olish va hodisa tarqatish markazi."""

    def __init__(self) -> None:
        self._observers: list[Observer] = []

    def subscribe(self, observer: Observer) -> None:
        if observer not in self._observers:
            self._observers.append(observer)

    def notify(self, event_name: str, payload: dict[str, Any], conn: sqlite3.Connection) -> None:
        for observer in self._observers:
            observer.update(event_name, payload, conn)


class OutboxNotificationObserver(Observer):
    """Ariza/tadbir/yangilik hodisalarida xabarni outbox navbatiga yozadi (xatoga chidamli)."""

    def update(self, event_name: str, payload: dict[str, Any], conn: sqlite3.Connection) -> None:
        message = payload.get("message")
        if not message:
            return
        user_id = payload.get("user_id")
        phone = payload.get("phone", "")
        chat_id = payload.get("telegram_chat_id", "")
        channel = payload.get("channel", "telegram")
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO notification_outbox (user_id, phone, telegram_chat_id, channel, message, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'queued', ?)
            """,
            (user_id, phone, chat_id, channel, message, now),
        )


class AuditLogObserver(Observer):
    """Barcha muhim tizim hodisalarini audit jurnaliga yozib boradi."""

    def update(self, event_name: str, payload: dict[str, Any], conn: sqlite3.Connection) -> None:
        actor_id = payload.get("actor_id") or payload.get("user_id")
        details = payload.get("audit_details") or json.dumps(payload, ensure_ascii=False)
        conn.execute(
            "INSERT INTO audit_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (actor_id, event_name, str(details)[:500], utc_now_iso()),
        )


# =============================================================================
# 2. STRATEGY PATTERNI — Bildirishnoma yuborish kanallari
# =============================================================================

class NotificationStrategy(ABC):
    """Bildirishnoma yuborish strategiyasi interfeysi."""

    @abstractmethod
    def send(self, recipient: str, message: str) -> tuple[bool, str]:
        """Xabarni yuboradi va (muvaffaqiyat, xato_xabari) juftligini qaytaradi."""


class TelegramBotStrategy(NotificationStrategy):
    """Telegram Bot API orqali xabar yuborish (token bo'lmasa yoki tarmoq uzilsa xato qaytaradi)."""

    def __init__(self, token: str = "", transport: Callable[[str, dict], bool] | None = None) -> None:
        self.token = token or settings.telegram_bot_token
        self._transport = transport

    def send(self, recipient: str, message: str) -> tuple[bool, str]:
        if not recipient:
            return False, "Telegram chat_id ulanmagan"
        if self._transport is not None:
            try:
                ok = self._transport(recipient, {"text": message})
                return (True, "") if ok else (False, "Transport rad etdi")
            except Exception as exc:
                return False, str(exc)
        if not self.token:
            return False, "TELEGRAM_BOT_TOKEN sozlanmagan (navbatda saqlandi)"
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        try:
            resp = httpx.post(url, json={"chat_id": recipient, "text": message}, timeout=5.0)
            if resp.status_code == 200 and resp.json().get("ok"):
                return True, ""
            return False, f"Telegram API xatosi: {resp.status_code}"
        except Exception as exc:
            return False, f"Tarmoq xatosi: {exc}"


class LocalDevSmsStrategy(NotificationStrategy):
    """Lokal ishlab chiqish uchun konsol/log SMS strategiyasi."""

    def send(self, recipient: str, message: str) -> tuple[bool, str]:
        if not recipient:
            return False, "Telefon raqami bo'sh"
        return True, ""


def dispatch_outbox(conn: sqlite3.Connection, strategy: NotificationStrategy | None = None) -> dict[str, int]:
    """Navbatdagi yuborilmagan xabarlarni yuborishga harakat qiladi (3 martagacha)."""
    sender = strategy or TelegramBotStrategy()
    rows = conn.execute(
        "SELECT id, telegram_chat_id, phone, message, attempts FROM notification_outbox WHERE status = 'queued' AND attempts < 3"
    ).fetchall()
    sent_count = 0
    failed_count = 0
    for row in rows:
        if isinstance(sender, TelegramBotStrategy) and not row["telegram_chat_id"]:
            # Foydalanuvchi hali Telegram botga ulanmagan — urinishni sarflamay navbatda qoldiramiz
            continue
        target = row["telegram_chat_id"] or row["phone"]
        ok, err = sender.send(target, row["message"])
        attempts = row["attempts"] + 1
        if ok:
            conn.execute(
                "UPDATE notification_outbox SET status = 'sent', attempts = ?, last_error = '', sent_at = ? WHERE id = ?",
                (attempts, utc_now_iso(), row["id"]),
            )
            sent_count += 1
        else:
            new_status = "failed" if attempts >= 3 else "queued"
            conn.execute(
                "UPDATE notification_outbox SET status = ?, attempts = ?, last_error = ? WHERE id = ?",
                (new_status, attempts, err[:240], row["id"]),
            )
            failed_count += 1
    return {"sent": sent_count, "queued_or_failed": failed_count}


# =============================================================================
# 3. FACTORY METHOD PATTERNI — Ko'p formatli Eksport va Import
# =============================================================================

class DataExporter(ABC):
    """Jadval ma'lumotlarini turli formatlarga eksport qiluvchi bazaviy klass."""

    content_type: str = "application/octet-stream"
    extension: str = "bin"

    @abstractmethod
    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        """Ma'lumotlarni bayt oqimi ko'rinishida qaytaradi."""


class CsvExporter(DataExporter):
    content_type = "text/csv; charset=utf-8"
    extension = "csv"

    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([sanitize_spreadsheet_cell(h) for h in headers])
        for row in rows:
            writer.writerow([sanitize_spreadsheet_cell(cell) for cell in row])
        return buf.getvalue().encode("utf-8-sig")


class JsonExporter(DataExporter):
    content_type = "application/json; charset=utf-8"
    extension = "json"

    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        records = [dict(zip(headers, row)) for row in rows]
        payload = {"title": title, "generated_at": utc_now_iso(), "count": len(records), "rows": records}
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


class ExcelExporter(DataExporter):
    content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    extension = "xlsx"

    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        wb = Workbook()
        ws = wb.active
        ws.title = "Hasharchi"
        ws.append([title])
        ws.append([sanitize_spreadsheet_cell(h) for h in headers])
        for row in rows:
            ws.append([sanitize_spreadsheet_cell(cell) for cell in row])
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()


class PdfExporter(DataExporter):
    content_type = "application/pdf"
    extension = "pdf"

    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        out = io.BytesIO()
        doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=30, bottomMargin=30)
        styles = getSampleStyleSheet()
        elements: list[Any] = [
            Paragraph(f"Hasharchi — {title}", styles["Title"]),
            Paragraph(f"Yaratilgan vaqt: {utc_now_iso()}", styles["Normal"]),
            Spacer(1, 12),
        ]
        table_data = [[str(h) for h in headers]] + [[str(c) for c in r] for r in rows]
        if len(table_data) == 1:
            table_data.append(["Ma'lumot topilmadi"] + [""] * (len(headers) - 1))
        table = Table(table_data, repeatRows=1)
        table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#176B4D")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C5D9CE")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F9F6")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ])
        )
        elements.append(table)
        doc.build(elements)
        return out.getvalue()


class ExporterFactory:
    """Format nomiga ko'ra mos eksportchi obyektini yaratuvchi fabrika."""

    _REGISTRY: dict[str, type[DataExporter]] = {
        "csv": CsvExporter,
        "json": JsonExporter,
        "xlsx": ExcelExporter,
        "excel": ExcelExporter,
        "pdf": PdfExporter,
    }

    @classmethod
    def create(cls, fmt: str) -> DataExporter:
        key = (fmt or "").strip().lower()
        exporter_cls = cls._REGISTRY.get(key)
        if not exporter_cls:
            raise ValueError(f"Qo'llab-quvvatlanmaydigan eksport formati: {fmt}")
        return exporter_cls()


class DataImporter(ABC):
    """Turli fayl formatlaridan lug'atlar ro'yxatini o'qish interfeysi."""

    @abstractmethod
    def parse(self, raw_bytes: bytes) -> list[dict[str, str]]:
        """Baytlarni qatorlar ro'yxatiga aylantiradi."""


class CsvImporter(DataImporter):
    def parse(self, raw_bytes: bytes) -> list[dict[str, str]]:
        text = raw_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items() if k} for row in reader]


class JsonImporter(DataImporter):
    def parse(self, raw_bytes: bytes) -> list[dict[str, str]]:
        data = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(data, dict) and "rows" in data:
            data = data["rows"]
        if not isinstance(data, list):
            raise ValueError("JSON fayl ro'yxat yoki {'rows': [...]} shaklida bo'lishi kerak.")
        return [{str(k).strip(): str(v).strip() for k, v in item.items()} for item in data if isinstance(item, dict)]


class ExcelImporter(DataImporter):
    def parse(self, raw_bytes: bytes) -> list[dict[str, str]]:
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        headers: list[str] = []
        result: list[dict[str, str]] = []
        for row in rows_iter:
            vals = ["" if v is None else str(v).strip() for v in row]
            if not any(vals):
                continue
            if not headers:
                # Agar 1-qator faqat sarlavha (1 ustun) bo'lsa, keyingisini ustun nomi deb olamiz
                if sum(1 for v in vals if v) == 1 and len(vals) > 1:
                    continue
                headers = vals
                continue
            record = {headers[i]: vals[i] if i < len(vals) else "" for i in range(len(headers)) if headers[i]}
            result.append(record)
        return result


class ImporterFactory:
    """Fayl kengaytmasiga ko'ra import parserini tanlaydi."""

    _REGISTRY: dict[str, type[DataImporter]] = {
        "csv": CsvImporter,
        "json": JsonImporter,
        "xlsx": ExcelImporter,
    }

    @classmethod
    def create(cls, filename: str) -> DataImporter:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        importer_cls = cls._REGISTRY.get(ext)
        if not importer_cls:
            raise ValueError("Faqat .xlsx, .csv yoki .json fayllar import qilinadi.")
        return importer_cls()


def generate_certificate_pdf(
    volunteer_name: str,
    event_title: str,
    cert_title: str,
    cert_code: str,
    hours_completed: float,
    rating: int,
    review_text: str,
    issued_at: str,
) -> bytes:
    """Ko'ngilli uchun rasmiy PDF sertifikat yaratadi."""
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=45, rightMargin=45, topMargin=55, bottomMargin=45)
    styles = getSampleStyleSheet()
    elements: list[Any] = [
        Paragraph("HASHARCHI VOLUNTEER CERTIFICATE", styles["Title"]),
        Spacer(1, 14),
        Paragraph(f"Sertifikat kodi: <b>{cert_code}</b>", styles["Normal"]),
        Spacer(1, 12),
        Paragraph(f"<b>{volunteer_name}</b>", styles["Heading1"]),
        Spacer(1, 6),
        Paragraph(f"Tadbir: <b>{event_title}</b>", styles["Heading3"]),
        Paragraph(f"Taqdirlash / Yo'nalish: {cert_title}", styles["Normal"]),
        Paragraph(f"Tasdiqlangan ish vaqti: <b>{hours_completed} soat</b>", styles["Normal"]),
        Paragraph(f"Tashkilotchi bahosi: {rating} / 5", styles["Normal"]),
    ]
    if review_text:
        elements.append(Spacer(1, 10))
        elements.append(Paragraph(f"Tashkilotchi izohi: <i>\"{review_text}\"</i>", styles["Normal"]))
    elements.append(Spacer(1, 22))
    elements.append(Paragraph(f"Berilgan sana: {issued_at[:10]}", styles["Normal"]))
    doc.build(elements)
    return out.getvalue()
