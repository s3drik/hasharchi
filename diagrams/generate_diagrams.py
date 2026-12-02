"""Hasharchi loyihasi uchun yangilangan UML va arxitektura diagrammalari."""

from __future__ import annotations

import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


OUT_DIR = Path(__file__).resolve().parent
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _run_dot(dot_src: str, out_png: Path) -> None:
    dot_file = out_png.with_suffix(".dot")
    dot_file.write_text(dot_src, encoding="utf-8")
    subprocess.run(["dot", "-Tpng", "-Gdpi=180", str(dot_file), "-o", str(out_png)], check=True)


def generate_use_case() -> None:
    dot_src = r"""
    digraph UseCase {
        rankdir=LR;
        fontname="DejaVu Sans";
        node [fontname="DejaVu Sans", fontsize=10];
        edge [fontname="DejaVu Sans", fontsize=9, color="#374151"];

        subgraph cluster_sys {
            label="«Hasharchi» Platformasi";
            style="rounded,filled";
            fillcolor="#F6F9F7";
            color="#176B4D";
            penwidth=1.6;

            node [shape=ellipse, style=filled, fillcolor="#FFFFFF", color="#176B4D"];
            UC1 [label="2-qadamli ro'yxatdan o'tish\nva Telegram OTP tasdiqlash"];
            UC2 [label="Ommaviy portfolio, sertifikat\nva reviewlarni ko'rish"];
            UC3 [label="Taklif havolasi (/join) orqali\ntadbirga biriktirilish"];
            UC4 [label="QR yoqilgan bo'lsa skaner\norqali davomat belgilash"];
            UC5 [label="Korxona va hujjat yuklab\ntashkilotchi arizasi berish"];
            UC6 [label="Tadbir, bo'limlar va ish\nboshqaruvchilarni tayinlash"];
            UC7 [label="Jadvalda volontyor keldi-ketti\n(tick) belgilash va eksport"];
            UC8 [label="Volontyorga sertifikat va\nbaho (review) yuborish"];
            UC9 [label="Tashkilotchi va tadbirlarni\ntasdiqlash / yangi Admin yaratish"];
        }

        node [shape=box, style="rounded,filled", fillcolor="#E7F2EC", color="#176B4D", penwidth=1.4];
        Vol [label="Volontyor\n(Aktor)"];
        Lead [label="Ish boshqaruvchi\n(Bo'lim Lead)"];
        Org [label="Tadbir asoschisi\n(Tashkilotchi)"];
        Admin [label="Administrator\n(.env / Sub-admin)", fillcolor="#0F172A", fontcolor="#FFFFFF", color="#0F172A"];
        Tg [label="Telegram Bot API\n(OTP & Eslatma)", fillcolor="#FEF3C7", color="#B45309"];

        Vol -> {UC1 UC2 UC3 UC4};
        Lead -> {UC7};
        Org -> {UC1 UC5 UC6 UC7 UC8};
        Admin -> {UC9};
        {UC1 UC6 UC8 UC9} -> Tg [style=dashed, label="navbat"];
    }
    """
    _run_dot(dot_src, OUT_DIR / "use_case.png")


def generate_class_diagram() -> None:
    dot_src = r"""
    digraph ClassDiagram {
        rankdir=TB;
        fontname="DejaVu Sans";
        node [shape=record, fontname="DejaVu Sans", fontsize=9, style=filled, fillcolor="#FFFFFF", color="#176B4D"];
        edge [fontname="DejaVu Sans", fontsize=8, color="#1F2937"];

        User [label="{User|- id: int\l- full_name: str\l- phone: str\l- role: volunteer\|organizer\|admin\l- company_name: str\l- organizer_status: str\l|+ register_volunteer()\l+ register_organizer()\l+ create_sub_admin()\l}"];
        Event [label="{Event|- id: int\l- title: str\l- invite_code: str\l- approval_status: str\l- qr_enabled: bool\l- qr_secret_token: str\l|+ create_event()\l+ toggle_event_qr()\l}"];
        Department [label="{Department|- id: int\l- name: str\l- location: str\l- capacity: int\l- lead_user_id: int\l|+ create_department()\l}"];
        Enrollment [label="{Enrollment|- id: int\l- assigned_role: str\l- joined_via: str\l|+ join_by_invite_code()\l+ assign_member()\l}"];
        Attendance [label="{AttendanceRecord|- work_date: str\l- check_in_at: str\l- check_out_at: str\l- worked_hours: float\l- method: qr\|lead_tick\l|+ volunteer_qr_checkin()\l+ lead_tick_attendance()\l}"];
        Certificate [label="{Certificate|- cert_code: str\l- hours_completed: float\l- rating: int\l- review_text: str\l|+ issue_certificate()\l}"];
        EventBus [fillcolor="#E7F2EC", label="{\<\<Observer\>\>\nEventBus||+ subscribe()\l+ notify()\l}"];
        ExporterFactory [fillcolor="#FEF3C7", color="#B45309", label="{\<\<Factory Method\>\>\nExporterFactory||+ create(fmt): DataExporter\l}"];

        User -> Event [label="1..* yaratadi"];
        Event -> Department [label="1..* bo'lim", arrowhead=diamond];
        Event -> Enrollment [label="1..* a'zo", arrowhead=diamond];
        Department -> Enrollment [label="0..* tayinlanadi"];
        Enrollment -> Attendance [label="0..* qayd"];
        Event -> Certificate [label="0..* beradi"];
        Attendance -> ExporterFactory [label="eksport", style=dashed];
        Enrollment -> EventBus [label="xabar", style=dashed];
    }
    """
    _run_dot(dot_src, OUT_DIR / "class_diagram.png")


def generate_layered_arch() -> None:
    dot_src = r"""
    digraph Layers {
        rankdir=TB;
        fontname="DejaVu Sans";
        node [shape=box, style="rounded,filled", fontname="DejaVu Sans", fontsize=10];
        edge [color="#176B4D", penwidth=1.5];

        L1 [label="1. ROLLARGA MOS TAQDIMOT QATLAMI (Presentation Layer)\n• Ommaviy Portal & Volontyor Portfolio (/volunteers/{id}, /me)\n• Alohida Tadbir Platformasi (/events/{id}: Bo'limlar, Davomat, Planlar, Jadvallar, Sertifikat)\n• Tashkilotchi Kabineti (/organizer) & Alohida Dark-Slate Admin Markazi (/admin)\n• Telegram Bot API (app/bot.py — 2-qadamli OTP, /events, /my, /hours)", fillcolor="#E7F2EC", color="#176B4D", width=7.8];
        L2 [label="2. BIZNES MANTIQ VA PATTERNLAR QATLAMI (Service & Patterns Layer)\n• app/services.py (Admin tasdiq zanjiri, Invite link, Bo'lim & Lead, Ixtiyoriy QR + Tick)\n• app/patterns.py (Observer EventBus, Strategy TelegramBot, Factory XLSX/CSV/JSON/PDF)\n• app/security.py (PBKDF2-SHA256, HMAC Sessiya/QR, Lockout, CSV Formula Guard)", fillcolor="#FFFFFF", color="#176B4D", width=7.8];
        L3 [label="3. MA'LUMOTLAR VA KONFIGURATSIYA QATLAMI (Data & Persistence Layer)\n• .env (Bosh Administrator va TELEGRAM_BOT_TOKEN)\n• SQLite (users, events, departments, enrollments, attendance_records, certificates, outbox)\n• uploads/ (Tashkilotchi hujjatlari va import qilingan jadvallar)", fillcolor="#FEF3C7", color="#B45309", width=7.8];

        L1 -> L2 [label=" HTTP / Webhook"];
        L2 -> L3 [label=" SQL tranzaksiyalar & .env"];
    }
    """
    _run_dot(dot_src, OUT_DIR / "layered_arch.png")


def generate_sequence_diagram() -> None:
    w, h = 1320, 760
    img = Image.new("RGB", (w, h), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    try:
        font_title = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 20)
        font_b = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 14)
        font_r = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans.ttf", 13)
    except Exception:
        font_title = ImageFont.load_default()
        font_b = ImageFont.load_default()
        font_r = ImageFont.load_default()

    draw.text((32, 20), "Ketma-ketlik diagrammasi: Taklif havolasi, Bo'limga biriktirish va Davomat (QR / Lead Tick)", fill="#0F4B36", font=font_title)

    actors = [
        ("Volontyor", 110),
        ("Event Portal\n(FastAPI)", 330),
        ("Service\n(services.py)", 570),
        ("SQLite DB", 810),
        ("Ish\nboshqaruvchi", 1030),
        ("Telegram\nOutbox", 1220),
    ]
    top_y, bot_y = 75, 715
    for name, x in actors:
        draw.rounded_rectangle([x - 75, top_y, x + 75, top_y + 46], radius=8, fill="#E7F2EC", outline="#176B4D", width=2)
        for idx, ln in enumerate(name.split("\n")):
            draw.text((x - 56, top_y + 6 + idx * 17), ln, fill="#0F4B36", font=font_b)
        for y in range(top_y + 52, bot_y, 12):
            draw.line([(x, y), (x, min(y + 6, bot_y))], fill="#9CA3AF", width=2)

    def arrow(x1: int, x2: int, y: int, label: str, dashed: bool = False, color: str = "#1F2937") -> None:
        if dashed:
            step = 10 if x2 > x1 else -10
            cur = x1
            while (cur < x2) if step > 0 else (cur > x2):
                nxt = min(cur + 6, x2) if step > 0 else max(cur - 6, x2)
                draw.line([(cur, y), (nxt, y)], fill=color, width=2)
                cur += step
        else:
            draw.line([(x1, y), (x2, y)], fill=color, width=2)
        direction = 1 if x2 > x1 else -1
        draw.polygon([(x2, y), (x2 - 9 * direction, y - 5), (x2 - 9 * direction, y + 5)], fill=color)
        tx = min(x1, x2) + 14
        draw.rectangle([tx - 4, y - 20, tx + len(label) * 7 + 8, y - 3], fill="#FFFFFF")
        draw.text((tx, y - 19), label, fill=color, font=font_r)

    arrow(110, 330, 160, "1. GET /join/{invite_code}")
    arrow(330, 570, 210, "2. join_by_invite_code(code, user_id)")
    arrow(570, 810, 260, "3. INSERT INTO enrollments")
    arrow(570, 1220, 310, "4. EventBus -> Outbox (Tadbirga qo'shildi)")
    arrow(1030, 570, 370, "5. Bo'lim va rol biriktirildi (masalan: Oshxona)")
    arrow(570, 810, 420, "6. UPDATE enrollments SET department_id=...")

    draw.rounded_rectangle([85, 455, 1290, 610], radius=8, fill="#FEF3C7", outline="#B45309", width=2)
    draw.text((100, 463), "[alt] Davomat usuli:", fill="#92400E", font=font_b)
    arrow(110, 570, 515, "A) Agar qr_enabled=True: Volontyor QR skanerlaydi -> volunteer_qr_checkin()", color="#92400E")
    arrow(1030, 570, 575, "B) Aks holda: Ish boshqaruvchi jadvalda ✓ Keldi/Ketdi bosadi -> lead_tick_attendance()", color="#176B4D")

    arrow(570, 810, 645, "7. INSERT/UPDATE attendance_records (check_in, check_out, worked_hours)")
    arrow(330, 110, 690, "8. Yangilangan tadbir portali va soatlar jadvali", dashed=True, color="#176B4D")

    img.save(OUT_DIR / "sequence_diagram.png")


if __name__ == "__main__":
    generate_use_case()
    generate_class_diagram()
    generate_layered_arch()
    generate_sequence_diagram()
    print("Diagrammalar yangilandi:", list(OUT_DIR.glob("*.png")))
