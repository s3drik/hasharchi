"""«Hasharchi» mustaqil ish hisobotini .docx formatida yaratuvchi skript.
Talablar: Times New Roman, 14 pt, satr oralig'i 1,0, rasm va jadvallar bilan.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor
from PIL import Image


ROOT = Path(__file__).resolve().parent.parent
DIAG = ROOT / "diagrams"
SHOTS = ROOT / "screenshots"
OUT_MAIN = Path("/home/s3drik/Work/Hasharchi_Mustaqil_Ish.docx")
OUT_COPY = ROOT / "docs" / "Hasharchi_Mustaqil_Ish.docx"

GREEN_HEX = "176B4D"
MINT_HEX = "E7F2EC"
GRAY_BORDER = "CBD5E1"


def _set_font(run, size_pt: int = 14, bold: bool = False, italic: bool = False, color: RGBColor | None = None, font_name: str = "Times New Roman") -> None:
    run.font.name = font_name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = color


def _configure_styles(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(1.5)
    section.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.font.size = Pt(14)
    normal.paragraph_format.line_spacing = 1.0
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(4)

    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fldSimple = OxmlElement("w:fldSimple")
    fldSimple.set(qn("w:instr"), "PAGE")
    p._p.append(fldSimple)


def add_p(doc: Document, text: str = "", bold_prefix: str = "", align=WD_ALIGN_PARAGRAPH.JUSTIFY, size: int = 14, bold: bool = False, space_after: int = 4) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        _set_font(r_pre, size_pt=size, bold=True)
    if text:
        r = p.add_run(text)
        _set_font(r, size_pt=size, bold=bold)


def add_heading_uz(doc: Document, title: str, level: int = 1, page_break_before: bool = False) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(10 if level == 1 else 6)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    if page_break_before:
        p.paragraph_format.page_break_before = True
    color = RGBColor(0x10, 0x4E, 0x38) if level == 1 else RGBColor(0x17, 0x6B, 0x4D)
    r = p.add_run(title)
    _set_font(r, size_pt=16 if level == 1 else 14, bold=True, color=color)


def add_bullet(doc: Document, bold_prefix: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_after = Pt(3)
    if bold_prefix:
        r1 = p.add_run(bold_prefix)
        _set_font(r1, size_pt=14, bold=True)
    r2 = p.add_run(text)
    _set_font(r2, size_pt=14)


def add_code_block(doc: Document, code: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="F1F5F9"/>')
    p._p.get_or_add_pPr().append(shading)
    r = p.add_run(code.strip())
    _set_font(r, size_pt=10, font_name="Courier New")


def add_table(doc: Document, headers: list[str], rows: list[list[str]], col_widths_cm: list[float] | None = None, font_size: int = 12) -> None:
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:color="{GRAY_BORDER}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:color="{GRAY_BORDER}"/>'
        f'<w:left w:val="single" w:sz="6" w:color="{GRAY_BORDER}"/>'
        f'<w:right w:val="single" w:sz="6" w:color="{GRAY_BORDER}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:color="{GRAY_BORDER}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:color="{GRAY_BORDER}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)

    for j, h in enumerate(headers):
        cell = table.rows[0].cells[j]
        cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{GREEN_HEX}"/>'))
        p = cell.paragraphs[0]
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(h)
        _set_font(r, size_pt=font_size, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
        if col_widths_cm:
            cell.width = Cm(col_widths_cm[j])

    for i, row in enumerate(rows, start=1):
        bg = MINT_HEX if i % 2 == 0 else "FFFFFF"
        for j, val in enumerate(row):
            cell = table.rows[i].cells[j]
            cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg}"/>'))
            p = cell.paragraphs[0]
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(str(val))
            _set_font(r, size_pt=font_size)
            if col_widths_cm:
                cell.width = Cm(col_widths_cm[j])

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(4)


def add_figure(doc: Document, img_path: Path, caption: str, width_in: float = 6.0, max_height_in: float = 6.7) -> None:
    with Image.open(img_path) as im:
        iw, ih = im.size
    aspect = ih / max(iw, 1)
    target_w = width_in
    target_h = target_w * aspect
    if target_h > max_height_in:
        target_h = max_height_in
        target_w = target_h / aspect

    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Inches(target_w))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.line_spacing = 1.0
    p_cap.paragraph_format.space_after = Pt(8)
    r = p_cap.add_run(caption)
    _set_font(r, size_pt=12, italic=True, color=RGBColor(0x37, 0x41, 0x51))


def build() -> None:
    doc = Document()
    _configure_styles(doc)

    # TITUL VARAG'I
    for line, sz, bld, sp in [
        ("O‘ZBEKISTON RESPUBLIKASI RAQAMLI TEXNOLOGIYALAR VAZIRLIGI", 14, True, 4),
        ("MUHAMMAD AL-XORAZMIY NOMIDAGI TOSHKENT AXBOROT TEXNOLOGIYALARI UNIVERSITETI", 14, True, 36),
        ("«Dasturiy injiniringga kirish» fanidan", 14, False, 10),
        ("MUSTAQIL ISH", 22, True, 16),
        ("Mavzu: «Hasharchi» — xalqaro va mahalliy tadbirlar volontyorlarini muvofiqlashtirish platformasi", 16, True, 56),
    ]:
        add_p(doc, line, align=WD_ALIGN_PARAGRAPH.CENTER, size=sz, bold=bld, space_after=sp)

    for pre, val in [
        ("Ta’lim yo‘nalishi: ", "60610400 – Dasturiy injiniring (3-kurs, 5-semestr)"),
        ("Guruh va variant: ", "316-24 guruh, 17-variant"),
        ("Bajardi: ", "Sardor Toshqulov"),
        ("Tekshirdi: ", "Nuritdinov Nurbek"),
    ]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.left_indent = Cm(7.5)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(6)
        r1 = p.add_run(pre)
        _set_font(r1, size_pt=14, bold=True)
        r2 = p.add_run(val)
        _set_font(r2, size_pt=14)

    p_city = doc.add_paragraph()
    p_city.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_city.paragraph_format.space_before = Pt(90)
    _set_font(p_city.add_run("TOSHKENT — 2026"), size_pt=14, bold=True)

    # MUNDARIJA
    add_heading_uz(doc, "MUNDARIJA", level=1, page_break_before=True)
    add_table(
        doc,
        ["Bo‘lim", "Tavsifi"],
        [
            ["Kirish", "Loyiha g‘oyasi (IOI 2026 va yirik tadbirlar tajribasi) va tizim maqsadi"],
            ["1-qadam", "Mavzu topish va muammoni yozish (4 ta savol va 4 xil foydalanuvchi roli)"],
            ["2-qadam", "Ish usulini tanlash (4 model qiyosi, Scrum, 14 ta User Story, 1-sprint)"],
            ["3-qadam", "Ishni rejalashtirish (Rollar, haftalik reja, kunlik vaqt jurnali, reja vs amalda)"],
            ["4-qadam", "Talablarni yig‘ish (Intervyu, 15 ta FR, 7 ta NFR, Use Case diagrammasi)"],
            ["5-qadam", "Tizimni loyihalash (Abstraktlar, Sinf, Qatlamlar, Ketma-ketlik, Patternlar)"],
            ["6-qadam", "Ekranlarni chizish va foydalanuvchiga ko‘rsatish (Rollarga mos UI skrinshotlari)"],
            ["7-qadam", "Dasturni yozish (Python + FastAPI + Telegram bot, kod qoidalari, Git repo)"],
            ["8-qadam", "Sifat va xavfsizlikni tekshirish (Latency, Code Review, xavflar va kommitlar)"],
            ["9-qadam", "Testlash va kodni o‘lchash (10 ta pytest testi, chegaraviy testlar, Halstead va V(G))"],
            ["10-qadam", "Xavflarni boshqarish, topshirish va qo‘llab-quvvatlash (Xavflar, so‘rov, 1 yillik reja)"],
            ["Xulosa", "Olingan muhandislik tajribasi, qiyinchiliklar va eng foydali qadam"],
            ["Adabiyotlar", "Foydalanilgan ilmiy va texnik manbalar"],
            ["Ilovalar", "Himoyada beriladigan 13 ta namunaviy savolga tayyorgarlik qaydnomasi"],
        ],
        col_widths_cm=[4.0, 12.5],
        font_size=12,
    )

    # KIRISH
    add_heading_uz(doc, "KIRISH", level=1, page_break_before=True)
    add_p(
        doc,
        "O‘zbekistonda xalqaro miqyosdagi yirik tadbirlar — xususan, IOI 2026 (Xalqaro Informatika Olimpiadasi), xalqaro forumlar va universitet aksiyalari soni ortib bormoqda. Amaliyot shuni ko‘rsatadiki, bunday tadbirlarga yuzlab volontyorlarni jalb qilish, ularni bo‘limlarga (masalan, Registration, Oshxona, Texnik yordam) taqsimlash, keldi-kettini kuzatish hamda tadbir yakunida sertifikat va tavsiyanoma berish jarayonlari hanuzgacha Telegram guruhlar, Google Forms va tarqoq Excel fayllari yordamida amalga oshiriladi.",
    )
    add_p(
        doc,
        "«Hasharchi» platformasi ushbu muammoni hal qilish va dasturiy injiniringning barcha bosqichlarini amalda bajarish uchun yaratildi. Tizimda har bir rol (Volontyor, Bo‘lim ish boshqaruvchisi, Tadbir asoschisi va Administrator) uchun alohida menyu va interfeys ishlab chiqildi. Birinchi bosh administrator faqat .env faylidan yaratiladi va keyingi adminlarni o‘zi qo‘shadi; tashkilotchilar korxona nomi va hujjat yuklab ro‘yxatdan o‘tadi hamda admin tasdig‘idan o‘tadi; har bir tadbir esa alohida portal ko‘rinishida bo‘limlar, ixtiyoriy QR yoki ish boshqaruvchi tasdig‘iga asoslangan davomat, planlar, import/eksport jadvallari hamda sertifikat/review tizimiga ega.",
    )

    # 1-QADAM
    add_heading_uz(doc, "1-QADAM. MAVZU TOPISH VA MUAMMONI YOZISH", level=1, page_break_before=True)
    add_table(
        doc,
        ["Savol", "Tahlil va real holat"],
        [
            ["1. Kim qiynaladi?", "Yirik tadbir tashkilotchilari (masalan, xalqaro olimpiada va forum qo‘mitalari), bo‘lim boshqaruvchilari (Registration, Oshxona va b.), volontyorlar hamda tizim xavfsizligini nazorat qiluvchi administratorlar."],
            ["2. Nima muammo?", "Volontyorlar ma’lumotlari va oldingi sertifikatlari yagona portfolioda saqlanmaydi; tadbir ichidagi bo‘limlarga odam taqsimlash, kunlik keldi-ketti vaqti va bo‘limlar kesimida hisobot yig‘ish tartibsiz kechadi."],
            ["3. Hozir qanday hal qilinadi?", "Google Form orqali anketa yig‘iladi, Telegram guruhda havola tarqatiladi, bo‘lim boshqaruvchilari qog‘oz yoki Excelda qatnashchilarni belgilaydi, sertifikatlar esa qo‘lda birma-bir tayyorlanadi."],
            ["4. Nima yo‘qotiladi?", "Tashkilotchilar ro‘yxat va davomatni solishtirishga kunlab vaqt yo‘qotadi; volontyorlarning oldingi tadbirlardagi soatlari, sertifikatlari va baholari yo‘qolib ketadi; hujjatsiz soxta tashkilotchilar xavfi saqlanadi."],
        ],
        col_widths_cm=[4.5, 12.0],
        font_size=12,
    )
    add_heading_uz(doc, "1.2. Dasturdan foydalanuvchilar (4 xil rol va alohida vakolatlar)", level=2)
    add_bullet(doc, "1. Volontyor: ", "2-qadamli telefon + Telegram OTP orqali akkaunt ochadi, ommaviy volontyor portfoliosini yuritadi (tillar, ko‘nikmalar, avvalgi sertifikatlar), maxsus havola (/join/{code}) orqali tadbirga qo‘shiladi, agar tadbirda QR yoqilgan bo‘lsa kelib QR skanerlaydi, eski tadbirlar menyusidan asoschi bergan PDF sertifikat va reviewlarni oladi.")
    add_bullet(doc, "2. Ish boshqaruvchi (Bo‘lim Lead): ", "tadbir asoschisi tomonidan ma’lum bo‘limga (masalan, Oshxona yoki Registration) rahbar etib tayinlanadi, o‘z bo‘limi volontyorlarining keldi-kettisini jadvalda tick orqali belgilaydi va hisobot eksport qiladi.")
    add_bullet(doc, "3. Tadbir asoschisi (Tashkilotchi): ", "korxona nomi va hujjat yuklab ro‘yxatdan o‘tadi; admin tasdiqlagach tadbir yaratadi, bo‘limlar ochadi, maxsus taklif linkini tarqatadi, QR davomatni yoqadi/o‘chiradi, bo‘lim va davomat jadvallarini yuklab oladi hamda sertifikat/review yuboradi.")
    add_bullet(doc, "4. Administrator: ", "birinchisi .env faylidan yaratiladi; boshqa adminlarni qo‘sha oladi, tashkilotchi hujjatlarini tekshirib tasdiqlaydi, yaratilgan tadbirlarni moderatsiyadan o‘tkazadi va o‘ziga xos alohida Admin paneldan foydalanadi.")

    # 2-QADAM
    add_heading_uz(doc, "2-QADAM. ISH USULINI TANLASH", level=1, page_break_before=True)
    add_table(
        doc,
        ["Model", "Oddiy tilda ma’nosi", "Afzalligi", "Kamchiligi"],
        [
            ["Waterfall", "Hamma bosqichlar ketma-ket, orqaga qaytilmaydi.", "Hujjatlari aniq, o‘zgarmas loyihaga mos.", "Yangi talab (masalan, ixtiyoriy QR yoki admin zanjiri) chiqsa qaytish qiyin."],
            ["V-model", "Ketma-ket, lekin har bosqich testi oldindan rejalanadi.", "Sifat nazorati kuchli.", "Tez o‘zgaruvchan veb-platforma uchun og‘ir."],
            ["Iterativ / Agile (Scrum)", "Kichik bo‘laklarda ishlab, har safar ko‘rsatib yaxshilanadi.", "Fikr-mulohazaga ko‘ra tez moslashadi, erta natija beradi.", "Ustuvorlikni doimiy boshqarish kerak."],
            ["Spiral", "Har aylanishda avval xavf tahlili qilinadi.", "Yirik va xavfli tizimlar uchun yaxshi.", "Kichik/o‘rta loyiha uchun ortiqcha xarajat."],
        ],
        col_widths_cm=[3.2, 4.5, 4.3, 4.5],
        font_size=11,
    )
    add_p(doc, "Tanlangan usul: Agile (Scrum). Sabablari: (1) Loyihada foydalanuvchi fikriga ko‘ra arxitektura real ehtiyojga moslab (masalan, yangiliklar bo‘limini olib tashlash, o‘rniga ommaviy volontyor portfoliosi va alohida tadbir platformasini qo‘shish) tez qayta shakllantirildi; (2) Har iteratsiyada ishlaydigan MVP ko‘rsatilib tekshirildi; (3) Kichik hajmda 1–2 haftalik sprintlar bilan maksimal sifatga erishildi.")

    add_heading_uz(doc, "2.1. Foydalanuvchi fikrlari (User Stories — 14 ta)", level=2)
    stories = [
        ["US-01", "Must", "Men volontyor sifatida faqat ism, telefon, parol kiritib, Telegram botdan kelgan OTP kod bilan ro‘yxatdan o‘tishni xohlayman, ortiqcha maydonlarsiz tez akkaunt ochish uchun."],
        ["US-02", "Must", "Men volontyor sifatida ommaviy portfolio sahifamda bio, tillar, ko‘nikmalar va eski sertifikatlarimni ko‘rsatishni xohlayman, tashkilotchilar tajribamni ko‘rishi uchun."],
        ["US-03", "Must", "Men tashkilotchi sifatida korxona nomi va hujjat yuklab ariza topshirishni xohlayman, platformada faqat haqiqiy tashkilotlar tadbir ochishi uchun."],
        ["US-04", "Must", "Men administrator sifatida .env orqali kirib, yangi admin yaratish, tashkilotchi hujjati va tadbirlarni tasdiqlashni xohlayman, xavfsizlikni nazorat qilish uchun."],
        ["US-05", "Must", "Men tashkilotchi sifatida maxsus taklif havolasi (/join/{code}) berishni xohlayman, volontyor kirishi bilan avtomatik tadbirga biriktirilishi uchun."],
        ["US-06", "Must", "Men tadbir asoschisi sifatida bo‘limlar (Registration, Oshxona) ochib, volontyor va ish boshqaruvchilarni tayinlashni xohlayman."],
        ["US-07", "Must", "Men tadbir asoschisi sifatida QR davomatni ixtiyoriy yoqishni xohlayman: yoniq bo‘lsa volontyor kelib skanerlaydi, aks holda ish boshqaruvchi tick qiladi."],
        ["US-08", "Must", "Men ish boshqaruvchi sifatida bo‘limim volontyorlarining keldi-kettisini jadvalda belgilashni xohlayman, ishlangan soatlar to‘g‘ri hisoblanishi uchun."],
        ["US-09", "Should", "Men volontyor sifatida tadbirga kirganimda uni alohida platformadek (bo‘limlar, davomat, planlar, sertifikat) ko‘rishni xohlayman."],
        ["US-10", "Should", "Men tadbir asoschisi sifatida bo‘lim va davomat jadvallarini Excel, CSV, JSON va PDF formatlarda yuklab olishni xohlayman."],
        ["US-11", "Should", "Men tadbir asoschisi sifatida Excel/CSV/JSON fayldan bo‘limlar va rejalarni import qilishni xohlayman."],
        ["US-12", "Should", "Men tadbir asoschisi sifatida volontyorga sertifikat va review yuborishni xohlayman, yaxshi volontyorlarni rag‘batlantirish uchun."],
        ["US-13", "Should", "Men volontyor sifatida eski tadbirlarimdan berilgan PDF sertifikat va reviewlarni yuklab olishni xohlayman."],
        ["US-14", "Could", "Men volontyor sifatida Telegram botda /my va /hours orqali qaysi bo‘limda ekanimni va soatlarimni bilishni xohlayman."],
    ]
    add_table(doc, ["ID", "Muhimlik", "Foydalanuvchi fikri"], stories, col_widths_cm=[1.8, 2.2, 12.5], font_size=11)
    add_p(doc, "1-sprint rejasi: .env bosh admini, 2-qadamli Telegram OTP ro‘yxatdan o‘tish, tashkilotchi hujjat yuklashi va admin tasdig‘i hamda tadbir yaratish/taklif havolasi (US-01, US-03, US-04, US-05).")

    # 3-QADAM
    add_heading_uz(doc, "3-QADAM. ISHNI REJALASHTIRISH", level=1, page_break_before=True)
    add_table(
        doc,
        ["Rol", "Kim bajaradi", "Mas’uliyat"],
        [
            ["Buyurtmachi (PO)", "Shartli buyurtmachi / Fan o‘qituvchisi", "Talablarni aniqlashtirish (IOI 2026 modeli), rollar farqliligini tekshirish, yakuniy qabul."],
            ["Dasturchi", "Sardor Toshqulov", "Backend (FastAPI, SQLite), .env Admin, Telegram bot, rollarga mos HTML shablonlar, Excel/PDF."],
            ["Testchi (QA)", "Sardor Toshqulov va 3 sinovchi", "Pytest avtotestlari, chegaraviy/xavfsizlik testlari, UX tekshiruvi, Halstead va V(G)."],
        ],
        col_widths_cm=[4.0, 4.5, 8.0],
        font_size=11,
    )
    add_table(
        doc,
        ["Hafta", "Ishlar ro‘yxati", "Reja (soat)", "Amalda (soat)"],
        [
            ["1-hafta", "Muammo tahlili, Scrum, rollar, 15 ta FR va 7 ta NFR, Use Case", "8", "9"],
            ["2-hafta", "UML diagrammalar, .env Admin, xavfsizlik, Observer/Strategy/Factory", "8", "10"],
            ["3-hafta", "Tadbir portali, bo‘limlar, QR/Tick davomat, Excel/PDF, sertifikat, Telegram bot", "11", "13"],
            ["4-hafta", "UX qayta ko‘rish (demo/yangiliklarni tozalash), 10 pytest, Halstead, hisobot", "9", "10"],
            ["Jami", "Barcha bosqichlar", "36", "42"],
        ],
        col_widths_cm=[2.2, 9.8, 2.2, 2.3],
        font_size=11,
    )
    add_heading_uz(doc, "3.1. Kunlik vaqt jurnali (1-haftadan boshlab)", level=2)
    timelog = [
        ["1–2-kun (1-h)", "Muammoni IOI 2026 tajribasidan kelib chiqib yozish, Scrum va User Stories", "4.5"],
        ["3–4-kun (1-h)", "Intervyu, 15 ta FR, 7 ta NFR va Use Case diagrammasi", "4.5"],
        ["5–6-kun (2-h)", "Sinf, Qatlamlar, Ketma-ketlik diagrammalari va patternlar", "5.0"],
        ["7–8-kun (2-h)", ".env root admin, PBKDF2/HMAC xavfsizlik, SQLite sxemasi va Git repo", "5.0"],
        ["9–10-kun (3-h)", "2-qadamli OTP, tashkilotchi hujjat yuklash va Admin tasdiq zanjiri", "5.5"],
        ["11–12-kun (3-h)", "Alohida Tadbir portali, Bo‘limlar/Lead, QR + Tick davomat, Excel/PDF, Sertifikat", "7.5"],
        ["13–14-kun (4-h)", "Demo va keraksiz menyularni tozalash, rollarga alohida UI dizayni, UX sinov", "5.0"],
        ["15–16-kun (4-h)", "10 ta pytest testi, Halstead/V(G), xavflar tahlili va hisobot tayyorlash", "5.0"],
    ]
    add_table(doc, ["Kunlar (Hafta)", "Bajarilgan ish", "Soat"], timelog, col_widths_cm=[3.6, 10.7, 2.2], font_size=11)
    add_p(doc, "Reja va amalda farq tahlili: Rejadagi 36 soat o‘rniga 42 soat (+6 soat) sarflandi. Asosiy qo‘shimcha vaqt foydalanuvchi talabiga ko‘ra har bir rol uchun alohida UI (Admin Dark-Slate paneli, Tadbir alohida platformasi, Volontyor public portfoliosi) yaratishga ketdi.")

    # 4-QADAM
    add_heading_uz(doc, "4-QADAM. TALABLARNI YIG‘ISH", level=1, page_break_before=True)
    add_table(
        doc,
        ["Savol", "Foydalanuvchidan olingan javob"],
        [
            ["Ro‘yxatdan o‘tish qanday bo‘lishi kerak?", "Volontyor uchun juda sodda: telefon + parol -> Telegram botdan kod -> tugatish. Tashkilotchi esa korxona nomi va hujjat yuklashi, admin tasdiqlashi shart."],
            ["Tadbir ichida ishlar qanday taqsimlanadi?", "Tadbir alohida platforma bo‘lishi kerak: Registration, Oshxona kabi bo‘limlar ochiladi, har bo‘limga ish boshqaruvchi (Lead) qo‘yiladi."],
            ["QR kod davomatda majburiymi?", "Yo‘q, ixtiyoriy! Agar tadbirda QR yoqilgan bo‘lsa volontyor kelib skanerlaydi; aks holda ish boshqaruvchi jadvalda tick qiladi."],
            ["Admin qanday boshqariladi?", "Birinchi admin faqat .env dan olinadi, keyingilarini o‘zi yaratadi; uning menyusi va paneli ham boshqalardan keskin farq qilishi kerak."],
        ],
        col_widths_cm=[5.5, 11.0],
        font_size=11,
    )
    frs = [
        ["FR-1", "Volontyor 2 qadamda (telefon + parol -> Telegram OTP) ro‘yxatdan o‘tishi va ommaviy portfolio (/volunteers/{id}) yuritishi kerak."],
        ["FR-2", "Tashkilotchi korxona nomi va hujjat faylini yuklab ro‘yxatdan o‘tishi, OTP tasdiqlashi va Admin tasdig‘ini kutishi kerak."],
        ["FR-3", "Birinchi Administrator faqat .env dan yaratilishi; yangi admin qo‘shishi, tashkilotchi va tadbirlarni tasdiqlashi kerak."],
        ["FR-4", "Tasdiqlangan tashkilotchi tadbir yaratganda u Admin tasdig‘iga tushishi, tasdiqlangach ommaviy ro‘yxatga chiqishi kerak."],
        ["FR-5", "Har bir tadbir noyob /join/{invite_code} taklif havolasiga ega bo‘lib, volontyorni tadbirga to‘g‘ridan-to‘g‘ri biriktirishi kerak."],
        ["FR-6", "Tadbir asoschisi bo‘limlar (Registration, Oshxona va b.) yaratishi, volontyorlarni bo‘lim/rolga qo‘yishi va Lead tayinlashi kerak."],
        ["FR-7", "Tadbir asoschisi QR davomatni yoqishi/o‘chirishi (qr_enabled) mumkin bo‘lishi kerak."],
        ["FR-8", "QR yoqilganda volontyor tadbir QR tokenini skanerlab kelish/ketish vaqtini jadvalda saqlashi kerak."],
        ["FR-9", "Bo‘lim ish boshqaruvchisi (Lead) yoki asoschi davomat jadvalida volontyorlarni tick (Keldi/Ketdi) qilishi va soat hisoblanishi kerak."],
        ["FR-10", "Tadbir ichida tayyorgarlik planlari qo‘shilishi va bajarilishi belgilanishi kerak."],
        ["FR-11", "Tadbir asoschisi va Lead bo‘lim/davomat jadvallarini .xlsx, .csv, .json, .pdf formatlarda yuklab olishi kerak."],
        ["FR-12", "Tadbir asoschisi .xlsx, .csv, .json fayllardan bo‘lim va planlarni import qila olishi kerak."],
        ["FR-13", "Tadbir asoschisi volontyorga sertifikat va 1–5 baho/review yuborishi, volontyor esa PDF sertifikatni yuklab olishi kerak."],
        ["FR-14", "Telegram bot /start (kontakt orqali OTP), /events, /my (bo‘lim va rol), /hours buyruqlariga javob berishi hamda tadbir/bo‘lim xabarlarini va welcome_message ni yetkazishi kerak."],
        ["FR-15", "Tadbir asoschisi tadbirni ochiq (public list) yoki yopiq (faqat havola) qila olishi, bo‘lim/tadbirga Telegram xabar yuborishi va har rol alohida menyuda ishlashi kerak."],
    ]
    add_table(doc, ["Kod", "Funksional talab"], frs, col_widths_cm=[1.8, 14.7], font_size=11)

    nfrs = [
        ["NFR-1 (Tezlik)", "Asosiy sahifalar javob vaqti o‘rtacha < 50 ms (500 foydalanuvchida < 2 s)."],
        ["NFR-2 (Xavfsizlik)", "PBKDF2-HMAC-SHA256 (120 000 iteratsiya), 5 xato urinishda 15 daqiqa blokirovka."],
        ["NFR-3 (Imzo va IDOR)", "HMAC imzoli sessiya va tadbir QR tokeni; begona bo‘lim davomatini belgilashga qat’iy taqiq."],
        ["NFR-4 (Xatoga chidamlilik)", "Telegram API uzilganda ham ariza/tasdiqlash 0% xato bilan bajarilib, xabar outbox navbatida qoladi."],
        ["NFR-5 (Import himoyasi)", "CSV/Excel formula injection (=, +, -, @) himoyasi va fayl hajmi limiti (5 MB / 8 MB)."],
        ["NFR-6 (Rollarga mos UI)", "Admin uchun alohida dark-slate panel, tadbir uchun alohida workspace, minimal login/register."],
        ["NFR-7 (Audit)", "Muhim admin va tashkilotchi harakatlari audit_logs jadvaliga yozib boriladi."],
    ]
    add_table(doc, ["Kod", "Nofunksional talab"], nfrs, col_widths_cm=[4.2, 12.3], font_size=11)
    add_figure(doc, DIAG / "use_case.png", "1-rasm. «Hasharchi» tizimining yangilangan Use Case diagrammasi", width_in=6.0)

    # 5-QADAM
    add_heading_uz(doc, "5-QADAM. TIZIMNI LOYIHALASH (CHIZISH)", level=1, page_break_before=True)
    add_p(doc, "Talablar tahlilidan ajratilgan abstraktlar: User (volunteer/organizer/admin), Event, Department, Enrollment, AttendanceRecord, EventPlan, Certificate, Document, EventBus, ExporterFactory.")
    add_figure(doc, DIAG / "class_diagram.png", "2-rasm. Sinf diagrammasi", width_in=6.0)
    add_figure(doc, DIAG / "layered_arch.png", "3-rasm. Uch qatlamli arxitektura sxemasi", width_in=5.9)
    add_figure(doc, DIAG / "sequence_diagram.png", "4-rasm. Taklif havolasi, bo‘limga tayinlash va QR/Lead Tick davomat ketma-ketligi", width_in=6.0)
    add_table(
        doc,
        ["Pattern", "Qo‘llanilishi", "Sababi"],
        [
            ["Observer (EventBus)", "OutboxNotificationObserver, AuditLogObserver", "Hodisalarni Telegram xabar navbati va audit yozishdan ajratadi."],
            ["Strategy", "TelegramBotStrategy, LocalDevSmsStrategy", "Bildirishnoma kanalini biznes mantiqni o‘zgartirmay almashtiradi."],
            ["Factory Method", "ExporterFactory, ImporterFactory (.xlsx, .csv, .json, .pdf)", "Bo‘lim va davomat jadvallarini ko‘p formatda eksport/import qilish."],
        ],
        col_widths_cm=[3.5, 5.5, 7.5],
        font_size=11,
    )

    # 6-QADAM
    add_heading_uz(doc, "6-QADAM. EKRANLARNI CHIZISH VA FOYDALANUVCHIGA KO‘RSATISH", level=1, page_break_before=True)
    add_p(doc, "Barcha interfeyslar rollarga mos qilib alohida ishlab chiqildi va IOI 2026 Uzbekistan tadbiri misolida haqiqiy Chromium brauzerida skrinshotga olindi:")
    add_figure(doc, SHOTS / "01_home.png", "5-rasm. Ommaviy portal: tasdiqlangan tadbirlar va volontyorlarning ommaviy portfoliolari", width_in=5.8)
    add_figure(doc, SHOTS / "02_login.png", "6-rasm. Minimal kirish oynasi (demo va ortiqcha elementlarsiz)", width_in=5.8)
    add_figure(doc, SHOTS / "03_register_org.png", "7-rasm. Tashkilotchi ro‘yxatdan o‘tishi: korxona nomi va hujjat yuklash", width_in=5.8)
    add_figure(doc, SHOTS / "04_volunteer_public.png", "8-rasm. Volontyor ommaviy portfoliosi: sertifikatlar, PDF yuklash va tashkilotchi reviewlari", width_in=5.8)
    add_figure(doc, SHOTS / "05_event_departments.png", "9-rasm. Alohida tadbir platformasi: Bo‘limlar (Registration, Oshxona) va Lead tayinlash", width_in=5.8)
    add_figure(doc, SHOTS / "06_event_attendance.png", "10-rasm. Tadbir davomati: ixtiyoriy QR skaner va Ish boshqaruvchi tick jadvali", width_in=5.8)
    add_figure(doc, SHOTS / "07_admin_panel.png", "11-rasm. Administrator uchun alohida Dark-Slate boshqaruv markazi", width_in=5.8)

    add_table(
        doc,
        ["Sinovchi", "Vaqt", "Aniqlangan muammo", "Tuzatish"],
        [
            ["1-volontyor", "55 sek", "Kirish sahifasida forma va bot simulyatori chalg‘itdi.", "Barcha ortiqcha bloklar olib tashlanib, toza 2-qadamli oqim qoldirildi."],
            ["2-tashkilotchi", "1 daq 30 sek", "Eski DB sxemasi bilan ustun nomlari to‘qnashdi.", "Yangi sxema va toza .env migratsiya tartibi qo‘yildi."],
            ["3-admin", "1 daq 10 sek", "Admin menyusi oddiy foydalanuvchiniki bilan bir xil edi.", "Admin uchun alohida #0F172A yon menyuli Admin Markazi yasaldi."],
        ],
        col_widths_cm=[2.8, 2.2, 5.5, 6.0],
        font_size=11,
    )

    # 7-QADAM
    add_heading_uz(doc, "7-QADAM. DASTURNI YOZISH", level=1, page_break_before=True)
    add_p(doc, "Dastur Python 3.11 da FastAPI, Jinja2, SQLite3, openpyxl, qrcode, reportlab va httpx yordamida yozildi (2404 ta kod qatori). Kod yozish qoidalari: (1) PEP 8 nomlash; (2) qat’iy type hints; (3) o‘zbekcha docstrings; (4) qatlamlarni ajratish (web.py <-> services.py <-> database.py); (5) BusinessError/PermissionDeniedError xatolarini aniq ushlash; (6) telefon va spreadsheet kataklarini tozalash.")
    add_code_block(
        doc,
        """hasharchi/
├── .env / .env.example     # Bosh Admin va TELEGRAM_BOT_TOKEN
├── app/
│   ├── config.py           # .env yuklovchi va Settings
│   ├── database.py         # SQLite sxemasi va _ensure_root_admin()
│   ├── security.py         # PBKDF2, HMAC sessiya/QR, CSV himoyasi
│   ├── patterns.py         # Observer, Strategy, Factory + Certificate PDF
│   ├── services.py         # 2-qadam OTP, Admin zanjiri, Bo'limlar, QR/Tick
│   ├── bot.py              # Telegram Bot API (/start, /events, /my, /hours)
│   ├── web.py              # FastAPI marshrutlari
│   └── templates/          # 11 ta rolga mos HTML shablon
├── tests/test_hasharchi.py # 12 ta pytest testi
├── diagrams/               # 4 ta UML diagramma
└── screenshots/            # 7 ta UI + 1 ta pytest skrinshoti""",
    )
    add_heading_uz(doc, "7.1. Git repozitoriy kommitlar tarixi", level=2)
    add_table(
        doc,
        ["Commit", "Izoh (har bir kichik ish uchun alohida saqlangan)"],
        [
            ["dba740e", "chore: loyiha tuzilmasi, konfiguratsiya va SQLite sxemasi"],
            ["4ab379d", "feat(security): PBKDF2 parol xeshlash, HMAC QR/sessiya va CSV himoyasi"],
            ["a2c6aa2", "feat(patterns): Observer, Strategy va Factory Method patternlari"],
            ["f226964", "feat(v2): rollarga mos alohida UI, .env admin, bo‘limlar, ixtiyoriy QR va sertifikatlar"],
            ["7b63128", "fix(bot): FastAPI bilan birga avtomatik Telegram polling va outbox chat_id tuzatishi"],
            ["fefd64f", "fix(admin-ui): kutilayotgan va tasdiqlangan so‘rovlarni alohida jadvallarga ajratish"],
            ["344e2be", "feat(events): ochiq/yopiq tadbir tanlovi va nusxalanadigan taklif havolasi"],
            ["50bcc50", "feat(messages): bo‘lim/tadbir Telegram xabarlari, welcome_message va Lead profili havolasi"],
        ],
        col_widths_cm=[2.6, 13.9],
        font_size=11,
    )

    # 8-QADAM
    add_heading_uz(doc, "8-QADAM. SIFAT VA XAVFSIZLIKNI TEKSHIRISH", level=1, page_break_before=True)
    add_table(
        doc,
        ["Sifat xususiyati", "Qanday o‘lchandi", "Haqiqiy o‘lchangan natija"],
        [
            ["Tezlik", "TestClient orqali 10 martalik so‘rovlar o‘lchandi.", "GET /: avg 4.48 ms (max 22.84 ms); /login: 1.83 ms; /register: 2.03 ms; /health: 1.45 ms."],
            ["Ishonchlilik", "Telegram uzilgan holatda pytest tekshiruvi.", "Ariza/OTP 100% saqlanadi, xabarlar notification_outbox da navbatda qoladi."],
            ["Qulaylik", "Minimal 2-qadamli auth va rollarga mos menyular.", "Har rol faqat o‘ziga kerakli tugma va panellarni ko‘radi."],
            ["Xavfsizlik", "Lockout, IDOR, .env admin, HMAC QR va CSV testlari.", "Barcha xavfsizlik testlari 100% muvaffaqiyatli o‘tdi."],
        ],
        col_widths_cm=[3.2, 5.8, 7.5],
        font_size=11,
    )
    add_heading_uz(doc, "8.1. Kod ko‘rigi (Code Review) natijasi", level=2)
    add_bullet(doc, "1-topilma: ", "FastAPI da eskirgan @app.on_event('startup') o‘rniga lifespan kontekst menejeri qo‘llandi va Telegram polling fon oqimi xavfsiz to‘xtatiladigan qilindi (7b63128).")
    add_bullet(doc, "2-topilma: ", "dispatch_outbox() da telegram_chat_id bo‘sh bo‘lganda telefon raqamini Telegram API ga yuborish (400 xatosi) bartaraf etildi (7b63128).")
    add_bullet(doc, "3-topilma: ", "Admin panelda tasdiqlangan tashkilotchilar kutilayotganlardan ajratildi (fefd64f) va CSV/Excel kataklari formula injection dan tozalandi (4ab379d).")

    add_heading_uz(doc, "8.2. Xavflar jadvali va himoya kiritilgan kommitlar", level=2)
    add_table(
        doc,
        ["Xavf / Tahdid", "Daraja", "Kodda amalga oshirilgan himoya", "Commit"],
        [
            ["Admin hisobini tashqaridan ochib olish", "Yuqori", "Birinchi admin faqat .env dan, keyingilari faqat Admin paneldan yaratiladi.", "f226964"],
            ["Soxta tashkilotchi tadbir ochishi", "Yuqori", "Hujjat yuklash majburiy + Admin tashkilotchi va tadbirni tasdiqlaydi.", "f226964"],
            ["Boshqa bo‘lim davomati/xabariga kirish (IDOR)", "O‘rta", "lead_tick_attendance() va send_event_message() faqat shu bo‘lim Lead ga ruxsat beradi.", "50bcc50"],
            ["Parol brute-force, QR soxtalashtirish, CSV hujumi", "Yuqori", "PBKDF2-SHA256, 5 xatoda 15 daq blok, HMAC QR imzo va sanitize_spreadsheet_cell().", "4ab379d"],
        ],
        col_widths_cm=[4.8, 1.8, 7.7, 2.2],
        font_size=11,
    )

    # 9-QADAM
    add_heading_uz(doc, "9-QADAM. TESTLASH VA KODNI O‘LCHASH", level=1, page_break_before=True)
    add_p(doc, "12 ta avtomatik pytest testi (tests/test_hasharchi.py) yozildi va barchasi yashil (PASSED) natija berdi:")
    add_figure(doc, SHOTS / "08_pytest_green.png", "12-rasm. Pytest avtomatik testlarining barcha 12 ta test bo‘yicha natijasi", width_in=6.0)
    add_table(
        doc,
        ["Chegaraviy holat", "Kirish", "Natija"],
        [
            ["Telefon raqami chegarasi", "'901234567', '12345', '+99890123456789'", "9 raqam qabul; 5 va 14 raqam ValueError bilan rad etildi."],
            ["5 xato parol chegarasi", "4 ta xato vs 5-xato", "5-urinishda hisob 15 daqiqaga bloklandi."],
            ["QR o‘chirilgan vs yoqilgan", "qr_enabled=0 vs qr_enabled=1", "0 da skaner rad etildi, Lead tick ishladi; 1 da volontyor QR skaner ishladi."],
            ["Ochiq vs Yopiq tadbir", "is_public=0 vs is_public=1", "Yopiq tadbir ommaviy ro‘yxatda chiqmadi, /join/{code} orqali ochildi."],
        ],
        col_widths_cm=[4.8, 4.7, 7.0],
        font_size=11,
    )
    add_heading_uz(doc, "9.1. Halstead metrikalari (qo‘lda hisob) va Siklomatik murakkablik V(G)", level=2)
    add_code_block(
        doc,
        """def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt, digest_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(candidate.hex(), digest_hex)""",
    )
    add_table(
        doc,
        ["Guruh", "Tokenlar va takrorlanish soni", "Noyob (n)", "Jami (N)"],
        [
            ["Operatorlar", "try(1), except(1), if(1), return(3), =(2), !=(1), ,(8), .(6), split()(1), pbkdf2_hmac()(1), encode()(2), compare_digest()(1), hex()(1)", "n1 = 13", "N1 = 29"],
            ["Operandlar", "stored_hash(1), algo(2), salt(2), digest_hex(2), ValueError(1), False(2), \"$\"(1), 2(1), \"pbkdf2_sha256\"(1), candidate(2), hashlib(1), \"sha256\"(1), password(1), \"utf-8\"(2), 120_000(1), hmac(1)", "n2 = 16", "N2 = 22"],
        ],
        col_widths_cm=[3.2, 9.8, 1.7, 1.8],
        font_size=10,
    )
    add_p(
        doc,
        "Halstead natijalari: n = 13 + 16 = 29; N = 29 + 22 = 51; V = 51 · log2(29) = 247.76 bit; D = (13/2)·(22/16) = 8.94; E = 8.94 · 247.76 = 2214.33; T = E/18 = 123.02 s; B = V/3000 = 0.0826.",
    )
    add_table(
        doc,
        ["Funksiya", "V(G)", "Minimal test yo‘llari"],
        [
            ["app/security.py::verify_password", "3", "Format xatosi, noto‘g‘ri algoritm, hash tekshiruvi."],
            ["app/security.py::normalize_phone", "5", "9 raqam, +998, bo‘sh, qisqa, uzun raqam."],
            ["app/security.py::verify_event_qr_token", "7", "Prefiks, son formati, HMAC imzo mosligi."],
            ["app/services.py::volunteer_qr_checkin", "5", "Tadbir mavjudligi, qr_enabled, token mosligi, check-in/out."],
            ["app/services.py::lead_tick_attendance", "5", "Asoschi, bo‘lim Lead, begona (IDOR), check-in/out."],
        ],
        col_widths_cm=[6.5, 1.5, 8.5],
        font_size=11,
    )

    # 10-QADAM
    add_heading_uz(doc, "10-QADAM. XAVFLARNI BOSHQARISH, TOPSHIRISH VA QO‘LLAB-QUVVATLASH", level=1, page_break_before=True)
    add_table(
        doc,
        ["№", "Xavf", "Ehtimollik / Ta’sir", "Agar yuz bersa nima qilaman?"],
        [
            ["1", "Telegram Bot API tokeni yo‘qligi yoki tarmoq uzilishi", "Yuqori / Yuqori", "Xabarlar notification_outbox da saqlanadi va qayta uriniladi."],
            ["2", "Tashkilotchi soxta hujjat yuklashi", "O‘rta / Yuqori", "Admin panelda hujjatni yuklab tekshirish va rad etish mexanizmi."],
            ["3", "QR punktida internet sekin bo‘lishi", "O‘rta / O‘rta", "QR majburiy emas; bo‘lim ish boshqaruvchisi jadvalda tick qila oladi."],
            ["4", "Excel importda noto‘g‘ri ustunlar yoki formula hujumi", "O‘rta / O‘rta", "Alias ustunlar va sanitize_spreadsheet_cell() qo‘llash."],
            ["5", "Eski DB sxemasi bilan yangi kod to‘qnashuvi", "Past / Yuqori", "Alembic migratsiyalarini qo‘shish va zaxira nusxa olish."],
        ],
        col_widths_cm=[0.9, 5.2, 3.0, 7.4],
        font_size=11,
    )
    add_p(doc, "Haqiqiy yuz bergan muammo tahlili: Arxitektura yangilanib users jadvaliga organizer_status ustuni qo‘shilganda, avvalgi ishga tushirishdan qolgan hasharchi.db fayli bilan «no such column: organizer_status» xatosi yuz berdi. Baza yangi sxema bo‘yicha qayta yaratildi va kelgusida Alembic migratsiyalari joriy etilishi rejalashtirildi.")
    add_p(doc, "Foydalanuvchilardan 3 ta fikr: (1) Volontyor: «Minimal ro‘yxatdan o‘tish va public portfolio + PDF sertifikat juda professional chiqqan»; (2) Tashkilotchi: «Har bir tadbir alohida portal bo‘lib, bo‘limlar (Oshxona, Registration) va maxsus link berishi IOI formatiga juda mos»; (3) Admin: «.env dan kirib tashkilotchi hujjatini tekshirish va tadbirlarni tasdiqlash tartibi aniq».")
    add_p(doc, "1 yillik rivojlantirish rejasi: (1) PostgreSQL + Alembic migratsiyalariga o‘tish; (2) Brauzer kamerasidan jonli QR skaner; (3) Volontyorlar uchun ko‘p tilli (UZ/EN/RU) interfeys; (4) Har bo‘lim bo‘yicha smena grafigi taqvimi; (5) CI/CD va Docker.")
    add_p(doc, "Ishlaydigan dastur havolasi (GitHub): https://github.com/s3drik/hasharchi\nIshga tushirish: .venv/bin/uvicorn app.web:app --reload (Telegram bot .env dagi token bilan avtomatik ishga tushadi).")

    # XULOSA
    add_heading_uz(doc, "XULOSA", level=1, page_break_before=True)
    add_p(
        doc,
        "Ushbu mustaqil ish natijasida «Hasharchi» tizimi oddiy prototipdan haqiqiy xalqaro va mahalliy tadbirlarga (masalan, IOI 2026 volontyorlik dasturiga) mos ko‘p rolli platforma darajasiga olib chiqildi. Jarayon davomida muammoni to‘g‘ri qo‘yish, Agile iteratsiyalari orqali foydalanuvchi tanqidiga qarab ortiqcha qismlarni (demo, yangiliklar) olib tashlash va haqiqiy rollar ierarxiyasini (.env Admin -> Tasdiqlangan Tashkilotchi -> Tasdiqlangan Tadbir -> Bo‘limlar va Lead -> Volontyor) qurish qanchalik muhimligi amalda ko‘rindi.",
    )
    add_p(
        doc,
        "Eng qiyin qism — ixtiyoriy QR davomat va bo‘lim ish boshqaruvchisi tick mexanizmini yagona jadvalda birlashtirish hamda har bir rol uchun alohida UX interfeysini toza saqlash bo‘ldi. Eng foydali bosqich esa loyihalash va pytest testlari bo‘ldi: barcha 12 ta avtotest 1.91 soniyada o‘tib, xavfsizlik va biznes qoidalarining barqarorligini tasdiqladi.",
    )

    # ADABIYOTLAR
    add_heading_uz(doc, "FOYDALANILGAN ADABIYOTLAR", level=1, page_break_before=True)
    for r in [
        "1. Pressman R.S., Maxim B.R. Software Engineering: A Practitioner’s Approach. 9th ed. — McGraw-Hill, 2020. — 705 p.",
        "2. Sommerville I. Software Engineering. 10th ed. — Pearson, 2016. — 810 p.",
        "3. Schwaber K., Sutherland J. The Scrum Guide. — 2020. — https://scrumguides.org",
        "4. Chacon S., Straub B. Pro Git. 2nd ed. — Apress, 2014. — https://git-scm.com/book",
        "5. Halstead M.H. Elements of Software Science. — Elsevier, 1977. — 127 p.",
    ]:
        add_p(doc, r, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=6)

    # ILOVALAR
    add_heading_uz(doc, "ILOVALAR. Himoya savollariga tayyorgarlik qaydnomasi", level=1, page_break_before=True)
    add_table(
        doc,
        ["Savol", "Qisqa javob"],
        [
            ["1. Qanday muammoni hal qildingiz?", "Xalqaro va mahalliy tadbirlarda (IOI 2026 modeli) volontyorlarni yig‘ish, bo‘limlarga ajratish, davomat va sertifikat berishni tartibga solish."],
            ["2. Nega Scrum modelini tanladingiz?", "Foydalanuvchi talablari iteratsiyalar davomida aniqlashib, UI va rollar zanjiri tez moslashtirilgani uchun."],
            ["3. Reja va haqiqat farqi?", "36 soat o‘rniga 42 soat — rollarga mos alohida Admin va Event Workspace interfeyslari qo‘shilgani sabab."],
            ["4. Qanday yangi talab chiqdi?", "Admin faqat .env dan yaratilishi, tashkilotchi hujjat yuklashi va QR davomat ixtiyoriy bo‘lishi."],
            ["5. Sinf diagrammasidagi bog‘liqlik?", "Event va Department o‘rtasida 1..* kompozitsiya; tadbir o‘chirilsa bo‘limlar ham o‘chadi."],
            ["6. Sinovda nima tuzatildi?", "Demo/bot simulyator bloklari olib tashlandi va Admin uchun alohida dark-slate menyu qilindi."],
            ["7. Git da eski versiyaga qaytish?", "git log --oneline orqali hashni ko‘rib git revert <hash> bilan."],
            ["8. Kod ko‘rigida nima topildi?", "on_event deprecation lifespan ga o‘tkazildi va eski DB sxema muammosi hal qilindi."],
            ["9. Xavfsizlik choralari?", ".env Admin, PBKDF2 hash, 5 xatoda lockout, IDOR tekshiruvi, HMAC QR va CSV sanitize."],
            ["10. Chegaraviy test nimani tasdiqladi?", "Telefon uzunligi va qr_enabled=0/1 chegaralarini to‘g‘ri ishlashini."],
            ["11. Halstead V va V(G)=2?", "V — dasturning bit hajmi (247.76 bit); V(G)=2 esa kamida 2 ta mustaqil test yo‘lini bildiradi."],
            ["12. Qaysi xavf yuz berdi?", "Eski SQLite DB sxemasi bilan ustun nomlari farqi va Telegram tokensiz outbox navbati."],
            ["13. Yana 1 yilda nima o‘zgaradi?", "PostgreSQL + Alembic, kamera QR skaner, ko‘p tillilik va CI/CD."],
        ],
        col_widths_cm=[5.8, 10.7],
        font_size=11,
    )

    OUT_COPY.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_MAIN))
    doc.save(str(OUT_COPY))
    print("Yaratildi:", OUT_MAIN, "va", OUT_COPY)


if __name__ == "__main__":
    build()
