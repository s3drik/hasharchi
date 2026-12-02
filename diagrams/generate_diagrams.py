"""Hasharchi loyihasi uchun UML va arxitektura diagrammalarini PNG formatida yaratish."""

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
            label="«Hasharchi» axborot tizimi";
            style="rounded,filled";
            fillcolor="#F4F9F6";
            color="#176B4D";
            penwidth=1.6;

            node [shape=ellipse, style=filled, fillcolor="#FFFFFF", color="#176B4D"];
            UC1 [label="Ro'yxatdan o'tish va\nTelegram OTP tasdiqlash"];
            UC2 [label="Tadbirlarni izlash\nva filtrlash"];
            UC3 [label="Rol va smenaga\nyozilish (Waitlist)"];
            UC4 [label="Yangiliklar va\nplanlarni ko'rish"];
            UC5 [label="Shaxsiy QR chipta va\nsoatlarni ko'rish"];
            UC6 [label="Tadbir, smena va\nrol yaratish"];
            UC7 [label="Arizalarni tasdiqlash /\nsabab bilan rad etish"];
            UC8 [label="QR orqali keldi-ketdi\nbelgilash (Check-in/out)"];
            UC9 [label="Hujjatlar va Excel/CSV/\nJSON/PDF import-eksport"];
            UC10 [label="Yangilik va plan\ne'lon qilish"];
            UC11 [label="Foydalanuvchini bloklash /\ntashkilotchini tasdiqlash"];
            UC12 [label="Telegram botda\neslatma olish"];
        }

        node [shape=box, style="rounded,filled", fillcolor="#E7F2EC", color="#176B4D", penwidth=1.4];
        Kongilli [label="Ko'ngilli\n(Aktor)"];
        Tashkilotchi [label="Tashkilotchi\n(Aktor)"];
        Admin [label="Administrator\n(Aktor)"];
        TgBot [label="Telegram Bot API\n(Tashqi tizim)", fillcolor="#FEF3C7", color="#B45309"];

        Kongilli -> {UC1 UC2 UC3 UC4 UC5};
        Tashkilotchi -> {UC1 UC6 UC7 UC8 UC9 UC10};
        Admin -> {UC11 UC9};
        {UC1 UC7 UC8 UC10} -> TgBot [style=dashed, label="navbat"];
        TgBot -> UC12;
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

        User [label="{User|- id: int\l- full_name: str\l- phone: str\l- password_hash: str\l- role: str\l- telegram_chat_id: str\l- is_verified: bool\l|+ register()\l+ verify_otp()\l+ authenticate()\l}"];
        Event [label="{Event|- id: int\l- title: str\l- category: str\l- district: str\l- event_date: str\l- status: str\l|+ create()\l+ cancel()\l+ list_filtered()\l}"];
        Shift [label="{Shift|- id: int\l- event_id: int\l- title: str\l- start_time: str\l- end_time: str\l|+ overlaps_with()\l}"];
        Role [label="{Role|- id: int\l- shift_id: int\l- name: str\l- capacity: int\l|+ free_slots()\l}"];
        Application [label="{Application|- id: int\l- status: str\l- qr_token: str\l- check_in_at: str\l- check_out_at: str\l- worked_hours: float\l|+ apply()\l+ review()\l+ scan_qr()\l}"];
        Plan [label="{Plan|- id: int\l- title: str\l- plan_date: str\l- checklist_json: str\l- status: str\l|+ toggle_task()\l}"];
        News [label="{News|- id: int\l- title: str\l- summary: str\l- category: str\l|+ publish()\l}"];
        Document [label="{Document|- id: int\l- title: str\l- file_name: str\l- format: str\l- row_count: int\l|+ import_data()\l+ export_data()\l}"];
        EventBus [fillcolor="#E7F2EC", label="{\<\<Observer\>\>\nEventBus|- observers: list\l|+ subscribe()\l+ notify()\l}"];
        ExporterFactory [fillcolor="#FEF3C7", color="#B45309", label="{\<\<Factory Method\>\>\nExporterFactory||+ create(fmt): DataExporter\l}"];

        User -> Event [label="1..* yaratadi", dir=forward];
        Event -> Shift [label="1..* iborat", arrowhead=diamond];
        Shift -> Role [label="1..* o'z ichiga oladi", arrowhead=diamond];
        User -> Application [label="1..* topshiradi"];
        Role -> Application [label="1..* qabul qiladi"];
        Event -> Plan [label="0..* reja", style=dashed];
        Event -> News [label="0..* e'lon", style=dashed];
        User -> Document [label="0..* yuklaydi"];
        Application -> EventBus [label="xabar beradi", style=dashed];
        Document -> ExporterFactory [label="foydalanadi", style=dashed];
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

        L1 [label="1. TAQDIMOT QATLAMI (Presentation Layer)\n• FastAPI + Jinja2 HTML/CSS (Bosh sahifa, Yangiliklar, Planlar, Hujjatlar, QR)\n• Telegram Bot API (app/bot.py — OTP, /events, /my, /hours, /news, /plans)", fillcolor="#E7F2EC", color="#176B4D", width=7.5];
        L2 [label="2. BIZNES MANTIQ VA PATTERNLAR QATLAMI (Service & Patterns Layer)\n• app/services.py (Auth, Smena/Rol sig'imi, Vaqt to'qnashuvi, Waitlist, QR davomat)\n• app/patterns.py (Observer EventBus, Strategy TelegramSender, Factory Import/Export)\n• app/security.py (PBKDF2-SHA256, HMAC Token/QR, Lockout, CSV Formula Guard)", fillcolor="#FFFFFF", color="#176B4D", width=7.5];
        L3 [label="3. MA'LUMOTLAR VA SAQLASH QATLAMI (Data & Persistence Layer)\n• app/database.py (SQLite: users, events, shifts, roles, applications, news, plans, documents, outbox)\n• Lokal fayllar ombori (uploads/ — import qilingan Excel, CSV, JSON hujjatlar)", fillcolor="#FEF3C7", color="#B45309", width=7.5];

        L1 -> L2 [label=" HTTP/Webhook so'rovlar"];
        L2 -> L3 [label=" SQL tranzaksiyalar & fayl oqimi"];
    }
    """
    _run_dot(dot_src, OUT_DIR / "layered_arch.png")


def generate_sequence_diagram() -> None:
    w, h = 1320, 780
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

    draw.text((32, 20), "Ketma-ketlik diagrammasi: Tadbirga yozilish, Waitlist va Telegram Outbox", fill="#104E38", font=font_title)

    actors = [
        ("Ko'ngilli", 110),
        ("Web UI\n(FastAPI)", 320),
        ("Service\n(apply_for_role)", 560),
        ("SQLite DB", 790),
        ("EventBus\n(Observer)", 1010),
        ("Telegram\nStrategy", 1210),
    ]
    top_y, bot_y = 75, 730
    for name, x in actors:
        draw.rounded_rectangle([x - 75, top_y, x + 75, top_y + 46], radius=8, fill="#E7F2EC", outline="#176B4D", width=2)
        lines = name.split("\n")
        for idx, ln in enumerate(lines):
            draw.text((x - 58, top_y + 6 + idx * 17), ln, fill="#104E38", font=font_b)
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

    arrow(110, 320, 165, "1. POST /roles/{id}/apply")
    arrow(320, 560, 220, "2. apply_for_role(user_id, role_id)")
    arrow(560, 790, 275, "3. Vaqt to'qnashuvi va sig'imni tekshirish")
    arrow(790, 560, 325, "4. Sig'im/holat (pending yoki waitlist)", dashed=True, color="#176B4D")
    arrow(560, 790, 380, "5. INSERT INTO applications")
    arrow(560, 1010, 435, "6. notify('application_created')")
    arrow(1010, 790, 490, "7. INSERT INTO notification_outbox (queued)")
    arrow(560, 1210, 545, "8. dispatch_outbox() -> Telegram send()")

    # Alt box for fault tolerance
    draw.rounded_rectangle([920, 565, 1295, 650], radius=8, fill="#FEF3C7", outline="#B45309", width=2)
    draw.text((935, 573), "[alt] Telegram API uzilgan bo'lsa:", fill="#92400E", font=font_b)
    draw.text((935, 595), "status='queued' saqlanadi (attempts+1).", fill="#78350F", font=font_r)
    draw.text((935, 616), "Ariza saqlash 0% xato bilan davom etadi.", fill="#78350F", font=font_r)

    arrow(560, 320, 685, "9. Natija (pending / waitlist)", dashed=True, color="#176B4D")
    arrow(320, 110, 718, "10. 303 Redirect + Tasdiq xabari", dashed=True, color="#176B4D")

    img.save(OUT_DIR / "sequence_diagram.png")


if __name__ == "__main__":
    generate_use_case()
    generate_class_diagram()
    generate_layered_arch()
    generate_sequence_diagram()
    print("Barcha diagrammalar yaratildi:", list(OUT_DIR.glob("*.png")))
