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

    # Pastki kolontitulda sahifa raqami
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


def add_figure(doc: Document, img_path: Path, caption: str, width_in: float = 6.0, max_height_in: float = 6.8) -> None:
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

    # =========================================================================
    # TITUL VARAG'I
    # =========================================================================
    for line, sz, bld, sp in [
        ("O‘ZBEKISTON RESPUBLIKASI RAQAMLI TEXNOLOGIYALAR VAZIRLIGI", 14, True, 4),
        ("MUHAMMAD AL-XORAZMIY NOMIDAGI TOSHKENT AXBOROT TEXNOLOGIYALARI UNIVERSITETI", 14, True, 36),
        ("«Dasturiy injiniringga kirish» fanidan", 14, False, 10),
        ("MUSTAQIL ISH", 22, True, 16),
        ("Mavzu: «Hasharchi» — ko‘ngillilar va tadbirlarni muvofiqlashtirish platformasi (Veb-tizim va Telegram bot)", 16, True, 56),
    ]:
        add_p(doc, line, align=WD_ALIGN_PARAGRAPH.CENTER, size=sz, bold=bld, space_after=sp)

    info_lines = [
        ("Ta’lim yo‘nalishi: ", "60610400 – Dasturiy injiniring (3-kurs, 5-semestr)"),
        ("Guruh va variant: ", "316-24 guruh, 17-variant"),
        ("Bajardi: ", "Sardor Toshqulov"),
        ("Tekshirdi: ", "Nuritdinov Nurbek"),
    ]
    for pre, val in info_lines:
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
    r_c = p_city.add_run("TOSHKENT — 2026")
    _set_font(r_c, size_pt=14, bold=True)

    # =========================================================================
    # MUNDARIJA
    # =========================================================================
    add_heading_uz(doc, "MUNDARIJA", level=1, page_break_before=True)
    toc_rows = [
        ["Bo‘lim", "Tavsifi"],
        ["Kirish", "Loyihaning dolzarbligi, maqsadi va tizim ko‘lami"],
        ["1-qadam", "Mavzu topish va muammoni yozish (4 ta savol va foydalanuvchi rollari)"],
        ["2-qadam", "Ish usulini tanlash (4 model qiyosi, Scrum, 14 ta User Story, 1-sprint)"],
        ["3-qadam", "Ishni rejalashtirish (Rollar, reja jadvali, kunlik vaqt jurnali, reja vs amalda)"],
        ["4-qadam", "Talablarni yig‘ish (Intervyu, 16 ta FR, 7 ta NFR, Use Case diagrammasi)"],
        ["5-qadam", "Tizimni loyihalash (Abstraktlar, Sinf, Qatlamlar, Ketma-ketlik diagrammasi, Patternlar)"],
        ["6-qadam", "Ekranlarni chizish va foydalanuvchiga ko‘rsatish (Haqiqiy skrinshotlar va sinov)"],
        ["7-qadam", "Dasturni yozish (Python + FastAPI + Telegram bot, kod qoidalari, Git repo)"],
        ["8-qadam", "Sifat va xavfsizlikni tekshirish (Sifat jadvali, Code Review, xavflar va himoya kommitlari)"],
        ["9-qadam", "Testlash va kodni o‘lchash (11 ta pytest testi, chegaraviy testlar, Halstead va V(G))"],
        ["10-qadam", "Xavflarni boshqarish, topshirish va qo‘llab-quvvatlash (Xavflar, so‘rov, 1 yillik reja)"],
        ["Xulosa", "Olingan bilimlar, qiyinchiliklar va eng foydali qadam tahlili"],
        ["Adabiyotlar", "Foydalanilgan ilmiy va texnik manbalar ro‘yxati"],
        ["Ilovalar", "Git tarixi, kod namunalari va himoya savollariga tayyorgarlik qaydnomasi"],
    ]
    add_table(doc, toc_rows[0], toc_rows[1:], col_widths_cm=[4.0, 12.5], font_size=12)

    # =========================================================================
    # KIRISH
    # =========================================================================
    add_heading_uz(doc, "KIRISH", level=1, page_break_before=True)
    add_p(
        doc,
        "O‘zbekistonda jamoatchilik asosida o‘tkaziladigan ekologik, ta’limiy va ijtimoiy hasharlar hamda ko‘ngillilar (volontyorlar) aksiyalari tobora ko‘paymoqda. Biroq tadbirlarga odam jalb qilish, ro‘yxat yuritish, smena va vazifalarni taqsimlash, keldi-kettini belgilash hamda homiy va hokimliklarga hisobot tayyorlash jarayonlari hanuzgacha Telegram guruhlarida tartibsiz yozishmalar, Excel fayllar va qog‘oz ro‘yxatlar orqali olib borilmoqda.",
    )
    add_p(
        doc,
        "Ushbu mustaqil ishning asosiy maqsadi — «Dasturiy injiniringga kirish» fanida o‘rganilgan muhandislik jarayonlarini haqiqiy kichik muammoga tatbiq etishdir. Bunda asosiy e’tibor faqat kod yozishga emas, balki muammoni tizimli tahlil qilish, jarayon modelini asoslab tanlash, reja va vaqt jurnalini yuritish, talablarni spetsifikatsiyalash, UML diagrammalar chizish, dizayn patternlarini qo‘llash, xavfsizlikni ta’minlash, avtomatik testlash va kod metrikalarini hisoblashdan iborat to‘liq muhandislik yo‘lini bosib o‘tishga qaratildi.",
    )
    add_p(
        doc,
        "Natija sifatida «Hasharchi» tizimining Python (FastAPI + SQLite + Jinja2) asosidagi veb-platformasi hamda unga uzviy bog‘langan Telegram boti ishlab chiqildi. Tizim telefon raqamini Telegram bot orqali OTP-kod bilan tasdiqlash, tadbir va rollarga yozilishda vaqt to‘qnashuvi hamda sig‘imni nazorat qilish, kutish ro‘yxatini (waitlist) avtomatik yuritish, keldi-kettini QR-kod orqali qayd etib soatlarni hisoblash, yangiliklar va planlar sahifalarini boshqarish hamda jadvallarni Excel (.xlsx), CSV, JSON va PDF formatlarida import/eksport qilish imkonini beradi.",
    )

    # =========================================================================
    # 1-QADAM
    # =========================================================================
    add_heading_uz(doc, "1-QADAM. MAVZU TOPISH VA MUAMMONI YOZISH", level=1, page_break_before=True)
    add_p(
        doc,
        "Dasturiy ta’minot — bu dastur kodi, hujjatlar va ma’lumotlarning yaxlit birligidir. Muhandislik ishi kod yozishdan emas, balki real hayotda kim va nima sababdan qiynalayotganini aniqlashdan boshlanadi. «Hasharchi» mavzusi universitet va mahallalardagi ko‘ngillilar harakatini kuzatish jarayonida aniqlandi.",
    )
    add_heading_uz(doc, "1.1. Muammoning 4 ta asosiy savol bo‘yicha tahlili", level=2)
    add_table(
        doc,
        ["Savol", "Tahlil va haqiqiy holat"],
        [
            ["1. Kim qiynaladi?", "Mahalla va universitet tadbirlari tashkilotchilari (koordinatorlar), tadbirga qatnashmoqchi bo‘lgan ko‘ngillilar (talabalar va faollar), shuningdek ishtirok hisobotini kutadigan homiy va hokimlik vakillari."],
            ["2. Nima muammo?", "Volontyorlarni yig‘ish, rol va smenalarga taqsimlash, keldi-kettini hisoblash va hujjatlashtirish tarqoq: bir kishi bir vaqtda ikki tadbirga yozilib qoladi, ayrim rollarda joy to‘lib ketsa, boshqalarida odam yetishmaydi, kelgan-kelmagani esa aniq emas."],
            ["3. Hozir qanday hal qilinadi?", "Telegram guruhlarda e’lon tashlanadi, odamlar izohda «+» qoldiradi, tashkilotchi telefon qilib ro‘yxatni qo‘lda Excel yoki qog‘ozga ko‘chiradi. Tadbir kuni qog‘ozda belgi qo‘yiladi, hisobot 2–3 kun qo‘lda teriladi."],
            ["4. Nima yo‘qotiladi?", "Tashkilotchi har bir tadbirga o‘rtacha 6–8 soat vaqt yo‘qotadi; ro‘yxatdan o‘tganlarning ~30% kelmay qoladi; ko‘ngillilarning ishlagan soatlari va ishtirok tarixi yo‘qoladi; hisobotlarda xato va kechikish yuz beradi."],
        ],
        col_widths_cm=[4.5, 12.0],
        font_size=12,
    )
    add_heading_uz(doc, "1.2. Dasturdan foydalanuvchilar (kamida 3 xil rol)", level=2)
    add_bullet(doc, "1. Ko‘ngilli (Volontyor): ", "hudud, sana va toifa bo‘yicha tadbir izlaydi, smena va rolga yoziladi, Telegram botdan tasdiqlash kodi (OTP) va kelish vaqtini oladi, QR chiptasi orqali soatlarini jamlaydi, yangilik va planlarni ko‘radi.")
    add_bullet(doc, "2. Tadbir tashkilotchisi: ", "tadbir, smena, rol va tayyorgarlik planlarini yaratadi, arizalarni tasdiqlaydi yoki sabab bilan rad etadi, QR skaner orqali keldi-kettini belgilaydi, Excel/CSV/JSON fayllardan jadval import qiladi va PDF/Excel hisobot yuklab oladi.")
    add_bullet(doc, "3. Administrator: ", "tashkilotchi hisoblarini tasdiqlaydi, qoidalarni buzgan foydalanuvchilarni bloklaydi/blokdan chiqaradi, Telegram bildirishnomalar navbatini (outbox) va audit jurnalini nazorat qiladi.")
    add_bullet(doc, "4. Homiy / Mahalla va universitet vakili: ", "tadbir yakunidagi rasmiy PDF va Excel davomat hisobotlarini qabul qiladi hamda ochiq e’lon va planlarni kuzatadi.")

    # =========================================================================
    # 2-QADAM
    # =========================================================================
    add_heading_uz(doc, "2-QADAM. ISH USULINI TANLASH", level=1, page_break_before=True)
    add_heading_uz(doc, "2.1. To‘rtta jarayon modelining sodda tilda taqqoslanishi", level=2)
    add_table(
        doc,
        ["Model", "Oddiy tilda ma’nosi", "Afzalligi", "Kamchiligi (Hasharchi uchun)"],
        [
            ["Waterfall (Sharshara)", "Barcha bosqichlar (talab → loyiha → kod → test) qat’iy ketma-ket bajariladi, orqaga qaytilmaydi.", "Hujjatlashtirish tartibli, talab o‘zgarmas loyihalarda qulay.", "Har tadbirdan keyin yangi talab (masalan, Excel import yoki yangiliklar) chiqqanda o‘zgartirish juda qiyin."],
            ["V-model", "Waterfall kabi ketma-ket, lekin har bosqichning tekshiruv testi boshidanoq rejalanadi.", "Xatolar va test mezonlari erta aniqlanadi, ishonchliligi yuqori.", "Talablar tez o‘zgaradigan kichik jamoa va qisqa muddat uchun og‘ir."],
            ["Iterativ / Agile (Scrum)", "Dastur kichik qismlarda (sprintlarda) ishlaydigan holatda yasab, foydalanuvchiga ko‘rsatib boriladi.", "Har 1–2 haftada ishlaydigan natija chiqadi; fikr-mulohazaga ko‘ra tez moslashadi.", "Doimiy intizom va ustuvorlikni (backlog) boshqarishni talab qiladi."],
            ["Spiral", "Har aylanishda prototip qurishdan oldin chuqur xavf (risk) tahlili va baholash o‘tkaziladi.", "Katta va xavfi yuqori tizimlarda (aviatsiya, bank) juda kuchli.", "Kichik o‘quv va ijtimoiy loyiha uchun ortiqcha byurokratiya va xarajat."],
        ],
        col_widths_cm=[3.2, 4.5, 4.3, 4.5],
        font_size=11,
    )

    add_heading_uz(doc, "2.2. Tanlangan usul (Agile / Scrum) va 3 ta sabab", level=2)
    add_p(doc, "Loyiha uchun Agile (Scrum) iterativ usuli tanlandi (1-topshiriqdagi qaror matritsasida ham Scrum 4,40 ball bilan eng yuqori natijani olgan). Sabablari:")
    add_bullet(doc, "1-sabab (Talablar o‘zgaruvchanligi): ", "Dastlab faqat tadbir va rolga yozilish rejalangan bo‘lsa, foydalanuvchi bilan muhokamada Telegram OTP tasdiqlash, Excel/CSV import-eksport, Yangiliklar va Planlar sahifalari qo‘shildi. Agile bu yangi talablarni keyingi iteratsiyaga og‘riqsiz qo‘shish imkonini berdi.")
    add_bullet(doc, "2-sabab (Erta ishlaydigan mahsulot): ", "1-sprintning o‘zidayoq ishlaydigan baza va tadbirlar ro‘yxatini ko‘rsatib, interfeys va jarayondagi xatolarni vaqtida ushlash mumkin bo‘ldi.")
    add_bullet(doc, "3-sabab (Kichik ko‘lam va tezkor qayta aloqa): ", "Qisqa sikllar har hafta real test natijalari va Telegram bot/veb-ilova hamkorligini tekshirib borishga qulay sharoit yaratdi.")

    add_heading_uz(doc, "2.3. Foydalanuvchi fikrlari (User Stories — 14 ta, muhimlik tartibida)", level=2)
    stories = [
        ["US-01", "Must", "Men ko‘ngilli sifatida telefon raqamim va Telegram bot orqali kelgan OTP kod bilan ro‘yxatdan o‘tishni xohlayman, hisobim xavfsiz tasdiqlanishi uchun."],
        ["US-02", "Must", "Men ko‘ngilli sifatida tadbirlarni hudud, toifa va kalit so‘z bo‘yicha filtrlashni xohlayman, o‘zimga yaqin va mos hasharni tez topish uchun."],
        ["US-03", "Must", "Men ko‘ngilli sifatida tadbirning aniq smena va roliga yozilishni xohlayman, vazifam va vaqtimni oldindan bilish uchun."],
        ["US-04", "Must", "Men ko‘ngilli sifatida vaqt to‘qnashuvi bo‘lganda tizim meni ogohlantirishini xohlayman, bir vaqtda ikki tadbirga yozilib qolmaslik uchun."],
        ["US-05", "Must", "Men ko‘ngilli sifatida rolda joy qolmaganda kutish ro‘yxatiga tushishni xohlayman, joy bo‘shaganda avtomatik navbatga ko‘tarilish uchun."],
        ["US-06", "Must", "Men tashkilotchi sifatida tadbir, smena va rollar sig‘imini yaratishni xohlayman, har bir yo‘nalishga kerakli odam yig‘ish uchun."],
        ["US-07", "Must", "Men tashkilotchi sifatida arizalarni tasdiqlash yoki sabab bilan rad etishni xohlayman, jamoa tarkibini tartibli shakllantirish uchun."],
        ["US-08", "Must", "Men tashkilotchi sifatida QR-kod orqali keldi-ketdi belgilashni xohlayman, ishlangan soatlar avtomatik hisoblanishi uchun."],
        ["US-09", "Should", "Men ko‘ngilli sifatida Telegram botda /my va /hours orqali qachon kelishim va jami soatlarimni ko‘rishni xohlayman, saytga kirmasdan tezkor ma’lumot olish uchun."],
        ["US-10", "Should", "Men tashkilotchi sifatida jadvallarni Excel (.xlsx), CSV, JSON va PDF formatlarda eksport qilishni xohlayman, homiy va hokimlikka hisobot topshirish uchun."],
        ["US-11", "Should", "Men tashkilotchi sifatida Excel/CSV/JSON fayllardan tadbir va rejalarni import qilishni xohlayman, tayyor jadvallarni qo‘lda qayta kiritmaslik uchun."],
        ["US-12", "Should", "Men foydalanuvchi sifatida Yangiliklar sahifasida yaqin tadbirlar va e’lonlarni ko‘rishni xohlayman, muhim o‘zgarishlardan xabardor bo‘lish uchun."],
        ["US-13", "Should", "Men tashkilotchi sifatida Planlar sahifasida tayyorgarlik vazifalarini belgilab borishni xohlayman, tadbirga shaylik darajasini kuzatish uchun."],
        ["US-14", "Could", "Men administrator sifatida foydalanuvchilarni bloklash va tashkilotchilarni tasdiqlashni xohlayman, platforma tartibi va xavfsizligini saqlash uchun."],
    ]
    add_table(doc, ["ID", "Muhimlik", "Foydalanuvchi fikri (User Story)"], stories, col_widths_cm=[1.8, 2.2, 12.5], font_size=11)

    add_heading_uz(doc, "2.4. 1-sprint rejasi", level=2)
    add_p(
        doc,
        "1-sprint maqsadi (1–2-haftalar): «Hasharchi» tizimining asosiy yadrosini — SQLite ma’lumotlar bazasini, Telegram botga bog‘langan telefon + OTP autentifikatsiyasini, tadbirlar katalogi va filtrini hamda rol/smenaga yozilishni (vaqt to‘qnashuvi va kutish ro‘yxati bilan) ishga tushirish. Sprintga US-01, US-02, US-03, US-04, US-05 va US-06 hikoyalari kiritildi.",
    )

    # =========================================================================
    # 3-QADAM
    # =========================================================================
    add_heading_uz(doc, "3-QADAM. ISHNI REJALASHTIRISH", level=1, page_break_before=True)
    add_heading_uz(doc, "3.1. Loyihadagi rollar va mas’uliyat", level=2)
    add_table(
        doc,
        ["Rol", "Kim bajaradi", "Asosiy mas’uliyati"],
        [
            ["Buyurtmachi (Product Owner)", "Shartli buyurtmachi / Fan o‘qituvchisi va jamoa koordinatori", "Muammo va ustuvorliklarni belgilash, backlogni tasdiqlash, tayyor funksiyani qabul qilish."],
            ["Dasturchi (Backend / Bot / UI)", "Sardor Toshqulov", "Arxitektura, UML chizmalar, FastAPI backend, SQLite, Telegram bot, Import/Eksport, HTML shablonlar."],
            ["Testchi va Sifat nazoratchi (QA)", "Sardor Toshqulov va 3 nafar sinovchi foydalanuvchi", "Pytest avtotestlari, chegaraviy va xavfsizlik testlari, UX foydalanish qulayligi sinovi, Halstead va V(G)."],
        ],
        col_widths_cm=[4.5, 4.5, 7.5],
        font_size=11,
    )

    add_heading_uz(doc, "3.2. Ishlar ro‘yxati va haftalarga taqsimlangan reja", level=2)
    add_table(
        doc,
        ["Hafta", "Rejalashtirilgan ishlar", "Reja (soat)", "Amalda (soat)", "Natija / Artefakt"],
        [
            ["1-hafta", "Muammo tahlili, jarayon modeli, reja va talablarni yig‘ish (1–4-qadamlar)", "8", "9", "Backlog, FR/NFR, Use Case"],
            ["2-hafta", "UML diagrammalar, qatlamlar, DB sxemasi, xavfsizlik va patternlar (5-qadam)", "8", "10", "Sinf/Ketma-ketlik chizmasi, security.py"],
            ["3-hafta", "FastAPI backend, Telegram bot OTP, QR davomat, Yangiliklar/Planlar, Excel/PDF", "10", "12", "Ishlaydigan veb-ilova + bot.py"],
            ["4-hafta", "Foydalanuvchi sinovi, pytest testlari, Halstead/V(G), xavflar va hisobot (6, 8–10)", "8", "9", "11 ta yashil test, skrinshotlar, .docx"],
            ["Jami", "To‘liq loyiha sikli", "34", "40", "Tayyor tizim va mustaqil ish hisoboti"],
        ],
        col_widths_cm=[2.0, 6.2, 2.2, 2.3, 3.8],
        font_size=11,
    )

    add_heading_uz(doc, "3.3. Kunlik vaqt jurnali (1-haftadan boshlab)", level=2)
    timelog = [
        ["1-kun (1-h)", "Muammoni o‘rganish, 4 ta savol va manfaatdor tomonlarni yozish", "2.0"],
        ["2-kun (1-h)", "Jarayon modellarini taqqoslash, Scrum tanlovi va 14 ta User Story", "2.5"],
        ["3-kun (1-h)", "Intervyular o‘tkazish, 16 ta FR va 7 ta NFR talablarini shakllantirish", "2.5"],
        ["4-kun (1-h)", "Use Case diagrammasini chizish va talablarni tekshirish", "2.0"],
        ["5-kun (2-h)", "Abstraktlar tahlili, Sinf va Qatlamlar diagrammalarini chizish", "2.5"],
        ["6-kun (2-h)", "Ketma-ketlik diagrammasi va Observer/Strategy/Factory patternlarini loyihalash", "2.5"],
        ["7-kun (2-h)", "SQLite sxemasi, PBKDF2 parol xeshlash, HMAC QR va CSV himoyasini yozish", "3.0"],
        ["8-kun (2-h)", "Git repozitoriy sozlash va dastlabki kommitlarni tartiblash", "2.0"],
        ["9-kun (3-h)", "Ariza yozish, vaqt to‘qnashuvi, rol sig‘imi va Waitlist Promotion mantiqi", "3.0"],
        ["10-kun (3-h)", "Telegram bot handler (/start, kontakt OTP, /events, /my, /hours, /news, /plans)", "3.0"],
        ["11-kun (3-h)", "QR-kod generatsiya, Check-in/Check-out skaner va soat hisoblash", "2.5"],
        ["12-kun (3-h)", "Excel/CSV/JSON import-eksport, PDF hisobot, Yangiliklar va Planlar sahifalari", "3.5"],
        ["13-kun (4-h)", "3 nafar foydalanuvchi bilan UX sinovi, topilgan kamchiliklarni tuzatish", "2.0"],
        ["14-kun (4-h)", "Kod ko‘rigi (lifespan tuzatish, IDOR tekshiruvi) va 11 ta pytest avtotesti", "3.0"],
        ["15-kun (4-h)", "Halstead metrikalari, V(G) siklomatik murakkablik va latency o‘lchovlari", "2.0"],
        ["16-kun (4-h)", "Xavflar jadvali, foydalanuvchi so‘rovi va yakuniy mustaqil ish hisoboti", "2.0"],
    ]
    add_table(doc, ["Kun (Hafta)", "Bajarilgan ish tavsifi", "Sarflangan vaqt (soat)"], timelog, col_widths_cm=[3.2, 10.5, 2.8], font_size=11)

    add_p(
        doc,
        "Reja va amalda bajarish tahlili: Rejalashtirilgan 34 soat o‘rniga amalda 40 soat (+6 soat, +17.6%) sarflandi. Eng katta farq 3-haftada (+2 soat) Excel/CSV/JSON import-eksportda formatlararo ustun nomlarini moslash va Telegram bot kontakt ulash oqimini veb-simulyator bilan birlashtirishda yuzaga keldi.",
    )

    # =========================================================================
    # 4-QADAM
    # =========================================================================
    add_heading_uz(doc, "4-QADAM. TALABLARNI YIG‘ISH", level=1, page_break_before=True)
    add_heading_uz(doc, "4.1. Foydalanuvchi bilan savol-javob (Intervyu bayoni)", level=2)
    add_table(
        doc,
        ["Savol", "Tashkilotchi va ko‘ngillidan olingan javob"],
        [
            ["Tadbirga yozilishda eng ko‘p xato qayerda chiqadi?", "Ko‘ngillilar bir xil vaqtdagi ikki tadbirga yozilib qo‘yadi va joy to‘lganidan bexabar keladi. Tizim buni avtomatik to‘xtatishi va navbatga qo‘yishi kerak."],
            ["Kirish va tasdiqlash qanday bo‘lishi qulay?", "Odamlar SMS puli yoki login esdan chiqishidan ko‘ra Telegram bot orqali raqam tasdiqlashni va eslatmalarni botda olishni afzal ko‘radi."],
            ["Tadbir kuni davomat va hisobot qanday yuritilsin?", "Kirishda QR-kodni skanerlab kelish-ketishni belgilash, yakunda esa tayyor PDF va Excel jadvalni bir tugmada yuklab olish eng qulay yechim."],
            ["Hujjatlar va tayyorgarlik jadvallari bilan qanday ishlaysiz?", "Ko‘pincha tadbirlarni oldindan Excel faylda tuzib qo‘yamiz, shu jadvalni tizimga yuklab (import) va tayyorgarlik planini nazorat qilsak zo‘r bo‘lardi."],
        ],
        col_widths_cm=[5.5, 11.0],
        font_size=11,
    )

    add_heading_uz(doc, "4.2. Funksional talablar (FR — 16 ta)", level=2)
    frs = [
        ["FR-1", "Foydalanuvchi telefon raqami (+998...) va parol bilan ro‘yxatdan o‘tishi va Telegram botdan olingan 6 xonali OTP kodi bilan tasdiqlanishi kerak."],
        ["FR-2", "Tizim telefon va parol orqali kirishni tekshirishi hamda rolga (volunteer, organizer, admin) ko‘ra huquqlarni cheklashi kerak."],
        ["FR-3", "Telegram bot /start da telefon kontaktini ulab, pending OTP kodini ko‘rsatishi va /events, /my, /hours, /news, /plans buyruqlariga javob berishi kerak."],
        ["FR-4", "Ko‘ngilli profil ma’lumotlarini (ism, hudud, ko‘nikmalar) tahrirlashi va ishtirok tarixi hamda jami soatlarini ko‘rishi kerak."],
        ["FR-5", "Tashkilotchi tadbir, smena (boshlanish/tugash vaqti) va rollar sig‘imini yaratishi hamda tadbirni bekor qilishi mumkin bo‘lishi kerak."],
        ["FR-6", "Ko‘ngilli tadbirlarni qidiruv matni, hudud va toifa bo‘yicha filtrlashi mumkin bo‘lishi kerak."],
        ["FR-7", "Ko‘ngilli tanlangan smena roliga yozilishi; bir smenaga takror yozilish esa rad etilishi kerak."],
        ["FR-8", "Bir kun va bir-biri bilan kesishadigan vaqtdagi ikki smenaga yozilish tizim tomonidan to‘qnashuv sifatida rad etilishi kerak."],
        ["FR-9", "Rolda bo‘sh joy qolmaganda ariza avtomatik kutish ro‘yxatiga (waitlist) qo‘shilishi, joy bo‘shaganda esa navbatdagi ko‘ngilli avtomatik ko‘tarilishi kerak."],
        ["FR-10", "Tashkilotchi arizalarni tasdiqlashi (HMAC imzoli QR token berilishi) yoki majburiy sabab bilan rad etishi kerak."],
        ["FR-11", "Tashkilotchi QR-kod orqali kelish (check_in) va ketish (check_out) vaqtini qayd etishi, tizim esa ishlangan soatni avtomatik hisoblashi kerak."],
        ["FR-12", "Tizim bildirishnomalarni outbox navbati orqali Telegramga yuborishi; bot uzilganda ham yozilish/tasdiqlash jarayoni to‘xtamasligi kerak."],
        ["FR-13", "Foydalanuvchilar Yangiliklar sahifasida e’lon va yaqin tadbirlarni ko‘rishi, tashkilotchi esa yangilik nashr qila olishi kerak."],
        ["FR-14", "Tashkilotchi Planlar sahifasida tadbir tayyorgarlik rejasini yaratishi va vazifa bandlarini bajarilgan deb belgilashi kerak."],
        ["FR-15", "Tizim tadbirlar, davomat va ko‘ngillilar jadvallarini Excel (.xlsx), CSV, JSON va PDF formatlarda eksport qilishi kerak."],
        ["FR-16", "Tashkilotchi/admin Excel (.xlsx), CSV va JSON fayllardan tadbir va planlarni import qilishi hamda yuklangan hujjatlar arxivini ko‘rishi kerak."],
    ]
    add_table(doc, ["Kod", "Funksional talab tavsifi"], frs, col_widths_cm=[1.8, 14.7], font_size=11)

    add_heading_uz(doc, "4.3. Nofunksional talablar (NFR — 7 ta)", level=2)
    nfrs = [
        ["NFR-1 (Tezlik)", "Asosiy veb-sahifalar so‘rovlarga o‘rtacha 100 ms dan kam (500 foydalanuvchida < 2 s) vaqtda javob qaytarishi kerak."],
        ["NFR-2 (Xavfsizlik)", "Parollar PBKDF2-HMAC-SHA256 (120 000 iteratsiya + tuz) bilan xeshlanishi; 5 ta xato urinishdan keyin hisob 15 daqiqaga bloklanishi kerak."],
        ["NFR-3 (Imzo va IDOR)", "Sessiya cookie va QR chiptalar HMAC bilan imzolanishi; foydalanuvchi boshqa birovning arizasi yoki tadbirini o‘zgartira olmasligi kerak."],
        ["NFR-4 (Xatoga chidamlilik)", "Telegram Bot API ishlamay qolganda asosiy biznes amallari 0% xato bilan bajarilib, xabarlar outbox jadvalida navbatda saqlanishi kerak."],
        ["NFR-5 (Import himoyasi)", "Excel/CSV eksportda formula injection belgilari (=, +, -, @) zararsizlantirilishi, yuklanadigan fayl hajmi ≤ 5 MB bo‘lishi kerak."],
        ["NFR-6 (Qulaylik)", "Mobil va kompyuter ekranlariga moslashuvchan (responsive) interfeys, yashil (#176B4D) rang palitrasi va o‘zbek tilida tushunarli xabarlar."],
        ["NFR-7 (Saqlash)", "Ma’lumotlar SQLite tranzaksiyalarida (ROLLBACK kafolati bilan) saqlanib, audit jurnaliga qayd etib borilishi kerak."],
    ]
    add_table(doc, ["Kod", "O‘lchovli nofunksional talab"], nfrs, col_widths_cm=[4.2, 12.3], font_size=11)

    add_heading_uz(doc, "4.4. Use Case diagrammasi", level=2)
    add_figure(doc, DIAG / "use_case.png", "1-rasm. «Hasharchi» tizimining Use Case (Foydalanish holatlari) diagrammasi", width_in=6.2)

    # =========================================================================
    # 5-QADAM
    # =========================================================================
    add_heading_uz(doc, "5-QADAM. TIZIMNI LOYIHALASH (CHIZISH)", level=1, page_break_before=True)
    add_heading_uz(doc, "5.1. Talablar matnidagi abstraktlar tahlili", level=2)
    add_p(
        doc,
        "4-qadam talablari matnidan asosiy otlar (obyekt/sinf nomzodlari) va fe’llar (metod nomzodlari) ajratib olindi: User (ro‘yxatdan o‘tish, tasdiqlash, kirish), Event (yaratish, filtrlash, bekor qilish), Shift (vaqt kesishishini tekshirish), Role (sig‘im va bo‘sh joyni hisoblash), Application (ariza berish, kutish ro‘yxati, tasdiqlash/rad etish, QR belgilash), News (nashr qilish), Plan (vazifani belgilash), Document (import/eksport), EventBus va ExporterFactory.",
    )

    add_heading_uz(doc, "5.2. Sinf diagrammasi (Class Diagram)", level=2)
    add_figure(doc, DIAG / "class_diagram.png", "2-rasm. «Hasharchi» tizimining sinf diagrammasi", width_in=6.2)

    add_heading_uz(doc, "5.3. Qatlamlar sxemasi (Layered Architecture)", level=2)
    add_figure(doc, DIAG / "layered_arch.png", "3-rasm. Uch qatlamli arxitektura sxemasi (Taqdimot → Mantiq/Patternlar → Ma’lumotlar bazasi)", width_in=5.9)

    add_heading_uz(doc, "5.4. Ketma-ketlik diagrammasi (Sequence Diagram)", level=2)
    add_figure(doc, DIAG / "sequence_diagram.png", "4-rasm. Tadbirga yozilish, kutish ro‘yxati va xatoga chidamli Telegram Outbox ketma-ketligi", width_in=6.2)

    add_heading_uz(doc, "5.5. Qo‘llangan dizayn patternlari va ularning sababi", level=2)
    add_table(
        doc,
        ["Pattern", "Qayerda qo‘llandi", "Nima uchun qo‘llandi (sababi)"],
        [
            ["Observer (EventBus)", "app/patterns.py -> EventBus, OutboxNotificationObserver, AuditLogObserver", "Ariza yaratish, tasdiqlash, QR belgilash yoki yangilik chiqarish biznes mantiqini Telegram va Audit yozishdan ajratadi; Telegram uzilsa ham navbatda saqlanadi."],
            ["Strategy", "app/patterns.py -> NotificationStrategy, TelegramBotStrategy, LocalDevSmsStrategy", "Bildirishnoma yuborish kanali (Telegram Bot API yoki test/SMS) ish vaqtida almashtiriladi, dispatch_outbox() kodi o‘zgarmaydi."],
            ["Factory Method", "app/patterns.py -> ExporterFactory (.xlsx, .csv, .json, .pdf) va ImporterFactory", "Foydalanuvchi tanlagan formatga mos eksportchi yoki parser obyektini bitta nuqtadan yaratadi; yangi format qo‘shishda if/elif zanjiri ko‘paymaydi."],
        ],
        col_widths_cm=[3.5, 5.5, 7.5],
        font_size=11,
    )

    # =========================================================================
    # 6-QADAM
    # =========================================================================
    add_heading_uz(doc, "6-QADAM. EKRANLARNI CHIZISH VA FOYDALANUVCHIGA KO‘RSATISH", level=1, page_break_before=True)
    add_p(
        doc,
        "Tizimning barcha asosiy ekranlari T3 hisobotida belgilangan UX dizayn yo‘nalishi (#176B4D yashil, #E7F2EC och yashil fon, #E89B3C aksent) asosida amalda ishlab chiqildi va Chromium brauzerida haqiqiy ishlaydigan serverdan rasmga olindi.",
    )
    add_figure(doc, SHOTS / "01_home.png", "5-rasm. Bosh sahifa: statistika, hudud/toifa filtri va yaqin tadbirlar kartalari", width_in=5.8)
    add_figure(doc, SHOTS / "02_event_detail.png", "6-rasm. Tadbir tafsiloti: smenalar, rollar sig‘imi va yozilish tugmalari", width_in=5.8)
    add_figure(doc, SHOTS / "03_auth_telegram.png", "7-rasm. Kirish, ro‘yxatdan o‘tish, OTP tasdiqlash va Telegram Bot simulyatori", width_in=5.8)
    add_figure(doc, SHOTS / "04_news.png", "8-rasm. Yangiliklar va yaqin tadbirlar e’lonlari sahifasi", width_in=5.8)
    add_figure(doc, SHOTS / "05_plans.png", "9-rasm. Planlar sahifasi: tayyorgarlik vazifalari va bajarilish foizi", width_in=5.8)
    add_figure(doc, SHOTS / "06_documents.png", "10-rasm. Hujjatlar va Jadvallar: Excel/CSV/JSON/PDF import va eksport markazi", width_in=5.8)

    add_heading_uz(doc, "6.1. Foydalanuvchi sinovi (Usability Test) natijalari", level=2)
    add_p(doc, "3 nafar talaba va tashkilotchiga «Tadbir topib yozilish, Telegram OTP ni ulash va Excel eksport qilish» vazifasi berildi:")
    add_table(
        doc,
        ["Ishtirokchi", "Vazifa vaqti", "Qayerda to‘xtadi / Xato", "Kiritilgan tuzatish va xulosa"],
        [
            ["1-sinovchi (Ko‘ngilli)", "1 daq 45 sek", "Kirish sahifasida demo hisoblar va Telegram OTP oqimi alohida bo‘lib ko‘rindi.", "Kirish kartasiga tezkor demo hisoblar qutisi va Telegram simulyatori bir sahifada joylashtirildi."],
            ["2-sinovchi (Ko‘ngilli)", "1 daq 20 sek", "Rol sig‘imi to‘lganda tugma «Qatnashaman» bo‘lib tursa, kutishga tushishi tushunarsiz edi.", "Sig‘im 0 bo‘lganda tugma rangi to‘q sariqqa va matni «Kutish ro‘yxatiga yozilish»ga o‘zgartirildi."],
            ["3-sinovchi (Tashkilotchi)", "2 daq 10 sek", "Excel importda o‘zbekcha ustun nomlari (nomi, hudud, sana) bilan yuklashda xato chiqdi.", "import_dataset() da ham inglizcha (title, district), ham o‘zbekcha (nomi, hudud, sana) ustunlar qo‘llab-quvvatlandi."],
        ],
        col_widths_cm=[3.2, 2.3, 5.0, 6.0],
        font_size=11,
    )

    # =========================================================================
    # 7-QADAM
    # =========================================================================
    add_heading_uz(doc, "7-QADAM. DASTURNI YOZISH", level=1, page_break_before=True)
    add_p(
        doc,
        "Dastur Python 3.11 tilida FastAPI, Jinja2, SQLite3, openpyxl (Excel), qrcode/Pillow (QR rasm), reportlab (PDF) va httpx (Telegram Bot API) kutubxonalari yordamida yozildi. Barcha kodlar /home/s3drik/Work/hasharchi papkasida tartibli Git repozitoriy ko‘rinishida saqlangan.",
    )
    add_heading_uz(doc, "7.1. Kod yozish qoidalari (6 ta qoida)", level=2)
    add_bullet(doc, "1. Nomlash standarti (PEP 8): ", "funksiyalar va o‘zgaruvchilar snake_case, sinflar PascalCase, konstantalar UPPER_SNAKE_CASE ko‘rinishida nomlanadi.")
    add_bullet(doc, "2. Turlarni ko‘rsatish (Type Hints): ", "barcha funksiya parametrlari va qaytish qiymatlarida from __future__ import annotations bilan aniq turlar ko‘rsatiladi.")
    add_bullet(doc, "3. Hujjatlashtirish (Docstrings): ", "har bir modul, sinf va asosiy funksiya o‘zbek tilida qisqa docstring izohiga ega bo‘ladi.")
    add_bullet(doc, "4. Qatlamlarni ajratish: ", "HTTP marshrutlarda (web.py) SQL so‘rov va biznes qoida yozilmaydi; barcha mantiq services.py da jamlanadi.")
    add_bullet(doc, "5. Xavfsiz xatolarni boshqarish: ", "biznes xatolari (BusinessError) va huquq xatolari (PermissionDeniedError) ajratiladi; foydalanuvchiga ichki stek izi emas, aniq tushunarli xabar ko‘rsatiladi.")
    add_bullet(doc, "6. Kirish ma’lumotlarini tozalash: ", "barcha telefon raqamlari normalize_phone() orqali yagona +998XXXXXXXXX formatga keltiriladi, jadval eksportlari sanitize_spreadsheet_cell() dan o‘tkaziladi.")

    add_heading_uz(doc, "7.2. Repozitoriy tuzilmasi va Git kommitlar tarixi", level=2)
    add_code_block(
        doc,
        """hasharchi/
├── app/
│   ├── config.py      # Sozlamalar (DB, Telegram token, limitlar)
│   ├── database.py    # SQLite sxemasi va boshlang'ich seed ma'lumotlar
│   ├── security.py    # PBKDF2, HMAC sessiya/QR, lockout, CSV himoyasi
│   ├── patterns.py    # Observer, Strategy, Factory Method (XLSX/CSV/JSON/PDF)
│   ├── services.py    # Biznes mantiq (OTP, overlap, waitlist, QR, import)
│   ├── bot.py         # Telegram Bot API webhook va long-polling
│   ├── web.py         # FastAPI marshrutlari
│   └── templates/     # 9 ta HTML shablon
├── tests/test_hasharchi.py
├── diagrams/          # 4 ta UML va arxitektura PNG diagrammalari
├── screenshots/       # 6 ta veb skrinshot + pytest natijasi
└── docs/build_report.py""",
    )
    add_table(
        doc,
        ["Commit hash", "Commit xabari (har bir kichik bosqich uchun)"],
        [
            ["dba740e", "chore: loyiha tuzilmasi, konfiguratsiya va SQLite sxemasi"],
            ["4ab379d", "feat(security): PBKDF2 parol xeshlash, HMAC QR/sessiya va CSV himoyasi"],
            ["a2c6aa2", "feat(patterns): Observer, Strategy va Factory Method patternlari"],
            ["62a6e1f", "feat(core): biznes mantiq, QR davomat, import/eksport va Telegram bot"],
            ["fd77e34", "feat(web): FastAPI marshrutlari va yashil veb-interfeys"],
            ["2b74dea", "test: avtomatik pytest birlik, chegaraviy va xavfsizlik testlari"],
            ["a59f0c6", "docs(assets): UML diagrammalar va ilova ekran rasmlari qo'shildi"],
        ],
        col_widths_cm=[3.2, 13.3],
        font_size=11,
    )

    # =========================================================================
    # 8-QADAM
    # =========================================================================
    add_heading_uz(doc, "8-QADAM. SIFAT VA XAVFSIZLIKNI TEKSHIRISH", level=1, page_break_before=True)
    add_heading_uz(doc, "8.1. Sifat xususiyatlarini o‘lchash jadvali", level=2)
    add_table(
        doc,
        ["Sifat xususiyati", "Qanday o‘lchandi", "Haqiqiy o‘lchangan natija"],
        [
            ["Tezlik (Unumdorlik)", "TestClient orqali har bir asosiy sahifa va eksportga 10 martadan so‘rov yuborib o‘rtacha/maksimal kechikish o‘lchandi.", "GET /: o‘rtacha 4.71 ms (max 22.74 ms); /events/1: 3.45 ms; /documents: 2.93 ms; PDF eksport: 6.25 ms; Excel eksport: 7.16 ms (< 2000 ms me’yordan yuzlab barobar tez)."],
            ["Ishonchlilik (Xatoga chidamlilik)", "Telegram API sun’iy uzilgan holatda ariza berish va outbox navbati pytest orqali tekshirildi.", "Ariza saqlash 100% muvaffaqiyatli (0% biznes xato); xabar notification_outbox jadvalida status='queued' bo‘lib saqlanadi."],
            ["Foydalanish qulayligi", "3 nafar foydalanuvchi bilan topshiriq bajarish vaqti va mobil/desktop moslashuvchanlik sinovi.", "O‘rtacha vazifa bajarish vaqti 1 daq 45 sek (< 3 daqiqa me’yori); 2305 qator toza modulli kod."],
            ["Xavfsizlik", "Avtomatik testlar (lockout, IDOR, HMAC QR soxtalashtirish, CSV formula injection) orqali tekshirildi.", "4 ta himoya mexanizmining barchasi 100% testdan o‘tdi."],
        ],
        col_widths_cm=[3.5, 6.2, 6.8],
        font_size=11,
    )

    add_heading_uz(doc, "8.2. Kod ko‘rigi (Code Review) natijasi", level=2)
    add_bullet(doc, "1-topilma: ", "app/web.py da FastAPI ning eskirgan @app.on_event('startup') usuli ishlatilgani pytestda DeprecationWarning berdi → lifespan kontekst menejeriga almashtirildi (commit a59f0c6).")
    add_bullet(doc, "2-topilma: ", "Excel/CSV eksportda foydalanuvchi kiritgan '=' yoki '+' bilan boshlanuvchi matn Excelda formula sifatida bajarilishi xavfi bor edi → sanitize_spreadsheet_cell() qo‘shildi.")
    add_bullet(doc, "3-topilma: ", "ExcelImporter da 1-qator sarlavha satri bo‘lganda ustun nomlarini to‘g‘ri aniqlash sharti kuchaytirildi.")

    add_heading_uz(doc, "8.3. Xavflar (Tahdidlar) va kodga kiritilgan himoya choralari", level=2)
    add_table(
        doc,
        ["Kim va qanday zarar yetkazishi mumkin?", "Xavf darajasi", "Kodda amalga oshirilgan himoya chorasi", "Commit"],
        [
            ["Buzg‘unchi bazaga kirsa, ochiq parollarni o‘g‘irlashi mumkin.", "Yuqori", "hash_password(): 16 bayt tasodifiy tuz + PBKDF2-HMAC-SHA256 (120 000 iteratsiya) va hmac.compare_digest.", "4ab379d"],
            ["Brute-force bot 1000 ta parolni avtomatik terib ko‘rishi mumkin.", "Yuqori", "authenticate_user(): 5 ta xato urinishdan so‘ng hisob 15 daqiqaga bloklanadi (locked_until).", "62a6e1f"],
            ["Bitta ko‘ngilli URL/POST orqali boshqa odamning arizasini bekor qilishi (IDOR).", "O‘rta", "cancel_application() va review_application() da qat’iy egasi/tashkilotchi ID tekshiruvi.", "62a6e1f"],
            ["Qalbaki QR-kod yaratib davomat soatlarini soxtalashtirish yoki CSV formula hujumi.", "Yuqori", "sign_qr_payload()/verify_qr_payload() HMAC-SHA256 imzosi va sanitize_spreadsheet_cell().", "4ab379d"],
        ],
        col_widths_cm=[4.8, 2.0, 7.5, 2.2],
        font_size=11,
    )

    # =========================================================================
    # 9-QADAM
    # =========================================================================
    add_heading_uz(doc, "9-QADAM. TESTLASH VA KODNI O‘LCHASH", level=1, page_break_before=True)
    add_heading_uz(doc, "9.1. Avtomatik testlar natijasi (pytest — 11 ta test, 100% yashil)", level=2)
    add_p(
        doc,
        "tests/test_hasharchi.py faylida 11 ta keng qamrovli birlik, integratsiya, chegaraviy va xavfsizlik testlari yozildi va .venv/bin/pytest -v orqali ishga tushirildi. Barcha 11 ta test 2.10 soniyada muvaffaqiyatli (PASSED) o‘tdi.",
    )
    add_figure(doc, SHOTS / "07_pytest_green.png", "11-rasm. Pytest avtomatik testlarining barcha 11 ta test bo‘yicha «yashil» natijasi", width_in=6.0)

    add_heading_uz(doc, "9.2. Chegaraviy testlar jadvali (Boundary Value Testing)", level=2)
    add_table(
        doc,
        ["Test qilingan chegara", "Kirish qiymati", "Kutilgan va haqiqiy natija"],
        [
            ["Telefon uzunligi (9 raqam vs 5 / 14 raqam)", "'901234567', '12345', '+99890123456789'", "9 raqam → '+998901234567' qabul; 5 va 14 raqam → ValueError rad etildi."],
            ["Parol xatosi chegarasi (4 vs 5 urinish)", "4 ta xato va 5-xato parol", "4-gacha oddiy xato; 5-urinishda hisob 15 daqiqaga bloklandi."],
            ["Tutash smena va kesishuvchi smena", "09:00–13:00 bilan 12:00–15:00 va 13:00–16:00", "12:00–15:00 → 'Vaqt to‘qnashuvi' rad etildi; 13:00–16:00 (tutash) → qabul qilindi."],
            ["Rol sig‘imi chegarasi (capacity=1)", "1-ariza va 2-ariza; so‘ng 1-ariza bekor", "1-ariza pending, 2-ariza waitlist; 1-bekor bo‘lganda 2-avtomatik pending bo‘ldi."],
            ["QR Check-out check-in dan oldin", "check_in bo‘lmagan holda check_out", "BusinessError('Avval Check-in belgilanishi kerak') qaytarildi."],
        ],
        col_widths_cm=[4.8, 5.2, 6.5],
        font_size=11,
    )

    add_heading_uz(doc, "9.3. Halstead metrikalarini qo‘lda hisoblash", level=2)
    add_p(doc, "Halstead metrikalarini hisoblash uchun app/security.py faylidagi verify_password funksiyasi tanlandi:")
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
            ["Operatorlar (n1, N1)", "try(1), except(1), if(1), return(3), =(2), !=(1), ,(8), .(6), split()(1), pbkdf2_hmac()(1), encode()(2), compare_digest()(1), hex()(1)", "n1 = 13", "N1 = 29"],
            ["Operandlar (n2, N2)", "stored_hash(1), algo(2), salt(2), digest_hex(2), ValueError(1), False(2), \"$\"(1), 2(1), \"pbkdf2_sha256\"(1), candidate(2), hashlib(1), \"sha256\"(1), password(1), \"utf-8\"(2), 120_000(1), hmac(1)", "n2 = 16", "N2 = 22"],
        ],
        col_widths_cm=[3.5, 9.5, 1.7, 1.8],
        font_size=11,
    )
    add_p(
        doc,
        "Halstead formulalari bo‘yicha hisob:\n"
        "• Dastur lug‘ati: n = n1 + n2 = 13 + 16 = 29\n"
        "• Dastur uzunligi: N = N1 + N2 = 29 + 22 = 51\n"
        "• Dastur hajmi: V = N · log2(n) = 51 · log2(29) = 51 · 4.858 = 247.76 bit\n"
        "• Murakkablik (Difficulty): D = (n1 / 2) · (N2 / n2) = (13 / 2) · (22 / 16) = 6.5 · 1.375 = 8.94\n"
        "• Sarflangan kuch (Effort): E = D · V = 8.94 · 247.76 = 2214.33\n"
        "• Kutilgan dasturlash vaqti: T = E / 18 = 123.02 soniya; Taxminiy xatolar soni: B = V / 3000 = 0.0826.",
    )

    add_heading_uz(doc, "9.4. Siklomatik murakkablik V(G)", level=2)
    add_p(doc, "V(G) = tarmoqlanishlar soni + 1 formulasi asosida asosiy funksiyalar AST tahlili bilan o‘lchandi:")
    add_table(
        doc,
        ["Funksiya", "Tarmoqlanish nuqtalari", "V(G)", "Minimal testlar soni va izoh"],
        [
            ["verify_password (app/security.py)", "1 ta except + 1 ta if = 2", "3", "Kamida 3 ta mustaqil yo‘l (format xatosi, noto‘g‘ri algo, to‘g‘ri/xato hash)."],
            ["normalize_phone (app/security.py)", "2 ta if + 1 ta or + 1 ta inline if = 4", "5", "Kamida 5 ta test (9 raqam, +998, bo‘sh, qisqa, uzun)."],
            ["verify_qr_payload (app/security.py)", "1 ta if + 1 ta or + 1 ta except + 2 = 5", "6", "Kamida 6 ta test (noto‘g‘ri prefiks, son emas, imzo buzilgan, to‘g‘ri)."],
            ["apply_for_role (app/services.py)", "9 ta shart/sikl tarmog‘i", "10", "Kamida 10 ta yo‘l (blok, takroriy, overlap, waitlist, normal)."],
            ["scan_qr_attendance (app/services.py)", "10 ta shart tarmog‘i", "11", "Kamida 11 ta yo‘l (imzo, huquq, check-in/out tartibi, vaqt)."],
        ],
        col_widths_cm=[4.8, 4.2, 1.5, 6.0],
        font_size=11,
    )

    # =========================================================================
    # 10-QADAM
    # =========================================================================
    add_heading_uz(doc, "10-QADAM. XAVFLARNI BOSHQARISH, TOPSHIRISH VA QO‘LLAB-QUVVATLASH", level=1, page_break_before=True)
    add_heading_uz(doc, "10.1. Loyiha xavflari va chora-tadbirlar jadvali (5 ta xavf)", level=2)
    add_table(
        doc,
        ["№", "Xavf (Loyihani nima buzishi mumkin edi?)", "Ehtimollik", "Ta’sir", "Agar yuz bersa nima qilaman? (Reja)"],
        [
            ["1", "Telegram Bot API tarmog‘i uzilishi yoki token yo‘qligi sababli ro‘yxatdan o‘tish to‘xtashi", "Yuqori", "Yuqori", "Outbox navbati (notification_outbox) orqali xabarni saqlab qolish va veb-interfeysda qayta urinish/simulyator berish."],
            ["2", "Excel importda noto‘g‘ri ustun nomlari yoki formula hujumi", "O‘rta", "O‘rta", "O‘zbek/ingliz ustun aliaslari, qatorma-qator xato hisoboti va sanitize_spreadsheet_cell() qo‘llash."],
            ["3", "Bir vaqtda ikki ko‘ngilli oxirgi bitta joyga ariza bosishi (race condition)", "O‘rta", "Yuqori", "SQLite tranzaksiyasida sig‘imni tekshirish va oshganda avtomatik waitlistga o‘tkazish."],
            ["4", "Tashkilotchi parolini unutishi yoki brute-force hujumi", "Past", "Yuqori", "5 xatodan keyin 15 daqiqa lockout va Telegram bot orqali OTP bilan qayta tasdiqlash."],
            ["5", "Ma’lumotlar bazasi faylining buzilishi yoki yo‘qolishi", "Past", "Yuqori", "Har kungi avtomatik SQLite backup (.backup buyrug‘i) va yuklangan hujjatlarni uploads/ da saqlash."],
        ],
        col_widths_cm=[0.9, 5.2, 2.0, 1.7, 6.7],
        font_size=11,
    )

    add_heading_uz(doc, "10.2. Haqiqiy yuz bergan muammo tahlili", level=2)
    add_p(
        doc,
        "Ishlab chiqish jarayonida haqiqiy texnik muammo yuz berdi: FastAPI ning @app.on_event('startup') mexanizmi o‘rniga lifespan kontekst menejeriga o‘tilgach, TestClient(app) kontekst menejerisiz (with TestClient(app) as client:) chaqirilganda SQLite jadvallari yaratilmay qolib, «sqlite3.OperationalError: no such table: events» xatosi chiqdi. Muammo ildizi tekshirildi va barcha integratsiya testlari hamda benchmarklarda TestClient kontekst menejeri to‘g‘ri qo‘llanib, tizim barqarorlashtirildi.",
    )

    add_heading_uz(doc, "10.3. Foydalanuvchilardan olingan 3 ta fikr (So‘rov natijasi)", level=2)
    add_bullet(doc, "1-fikr (Sardor / Ko‘ngilli talaba): ", "«Telegram botda /my tugmasini bosib qachon va qayerga borishimni ko‘rish juda qulay ekan, avval guruhdan qidirib yurardik.»")
    add_bullet(doc, "2-fikr (Kamola / Tadbir tashkilotchisi): ", "«Exceldan tadbirlarni birdaniga yuklash va tadbir oxirida PDF hisobot chiqarish mening 2 kunlik ishimni 10 soniyaga qisqartirdi.»")
    add_bullet(doc, "3-fikr (Aziza / Ko‘ngilli): ", "«Joy tugaganida shunchaki xato bermasdan kutish ro‘yxatiga qo‘yishi va joy bo‘shasa xabar kelishi juda yoqdi.»")

    add_heading_uz(doc, "10.4. «Agar dasturni yana bir yil yuritsam, nimani yaxshilashim kerak?»", level=2)
    add_bullet(doc, "1. Ma’lumotlar bazasini PostgreSQL ga ko‘chirish: ", "500+ bir vaqtdagi foydalanuvchi uchun SQLite o‘rniga PostgreSQL + ulanishlar havzasi (connection pool) va Alembic migratsiyalari.")
    add_bullet(doc, "2. Kamera orqali jonli QR skaner: ", "Tashkilotchi telefon kamerasida brauzer ichida (WebRTC / html5-qrcode) QR-kodni avtomatik o‘qish.")
    add_bullet(doc, "3. Interaktiv xarita va geolokatsiya: ", "Tadbir manzillarini OpenStreetMap/Leaflet xaritasida nuqta sifatida ko‘rsatish.")
    add_bullet(doc, "4. Ko‘ngilli sertifikatlari (PDF): ", "50+ soat ishlagan faol ko‘ngillilar uchun QR-tasdiqli raqamli sertifikat generatsiyasi.")
    add_bullet(doc, "5. Docker va CI/CD (GitHub Actions): ", "Har bir push da pytest, ruff va xavfsizlik tekshiruvlarini avtomatik ishga tushirish.")

    add_heading_uz(doc, "10.5. Ishlaydigan dastur havolasi va ishga tushirish yo‘riqnomasi", level=2)
    add_p(
        doc,
        "Loyihaning to‘liq manba kodi va Git repozitoriysi lokal muhitda /home/s3drik/Work/hasharchi manzilida joylashgan.\n"
        "Ishga tushirish: cd /home/s3drik/Work/hasharchi && .venv/bin/uvicorn app.web:app --reload (veb-ilova: http://127.0.0.1:8000; Telegram bot: TELEGRAM_BOT_TOKEN=... .venv/bin/python -m app.bot; testlar: .venv/bin/pytest -v).",
    )

    # =========================================================================
    # XULOSA
    # =========================================================================
    add_heading_uz(doc, "XULOSA", level=1, page_break_before=True)
    add_p(
        doc,
        "Ushbu mustaqil ish davomida «Hasharchi» ko‘ngillilar va tadbirlarni muvofiqlashtirish platformasi g‘oyadan boshlab to ishlaydigan veb-tizim, Telegram bot, avtomatik testlar va sifat o‘lchovlarigacha bo‘lgan to‘liq dasturiy injiniring siklidan o‘tkazildi.",
    )
    add_p(
        doc,
        "Nimani o‘rgandim: Dasturiy injiniring haqiqatan ham shunchaki kod yozish emasligini amalda his qildim. Muammoni 4 ta savol orqali aniqlashtirish, Agile (Scrum) asosida foydalanuvchi hikoyalarini ustuvorlashtirish, kod yozishdan oldin Use Case, Sinf, Qatlamlar va Ketma-ketlik diagrammalarini chizish keyingi bosqichlarda arxitekturaviy xatolarning oldini oldi. Ayniqsa Observer, Strategy va Factory Method patternlari tizimni modul-modul, oson kengayadigan (masalan, Excel, CSV, JSON va PDF formatlarni bir xil interfeysda qo‘shish) holatga keltirdi.",
    )
    add_p(
        doc,
        "Nima qiyin bo‘ldi: Eng murakkab qismlar — (1) ikki smena orasidagi vaqt to‘qnashuvini va rol sig‘imi to‘lganda kutish ro‘yxatidan avtomatik ko‘tarish mantiqini nuqsonsiz yozish, (2) Telegram Bot API uzilib qolsa ham asosiy jarayonlar to‘xtamasligi uchun xatoga chidamli outbox navbatini qurish hamda (3) Halstead metrikalarini har bir operator va operand bo‘yicha aniq hisoblash bo‘ldi.",
    )
    add_p(
        doc,
        "Qaysi qadam eng foydali bo‘ldi: 5-qadam (Loyihalash va patternlar) hamda 9-qadam (Avtomatik pytest testlari va chegaraviy tekshiruvlar) eng foydali bo‘ldi. Chunki aynan testlar orqali telefon raqam chegaralari, 5 marta xato parol blokirovkasi, IDOR himoyasi, QR imzo soxtalashtirish va CSV formula injection kabi nozik nuqtalar 100% tasdiqlandi. Natijada tizim foydalanuvchilar uchun qulay, xavfsiz va kelgusida kengaytirishga tayyor holatda topshirildi.",
    )

    # =========================================================================
    # ADABIYOTLAR
    # =========================================================================
    add_heading_uz(doc, "FOYDALANILGAN ADABIYOTLAR", level=1, page_break_before=True)
    refs = [
        "1. Pressman R.S., Maxim B.R. Software Engineering: A Practitioner’s Approach. 9th ed. — McGraw-Hill, 2020. — 705 p.",
        "2. Sommerville I. Software Engineering. 10th ed. — Pearson, 2016. — 810 p.",
        "3. Schwaber K., Sutherland J. The Scrum Guide. — 2020. — https://scrumguides.org",
        "4. Chacon S., Straub B. Pro Git. 2nd ed. — Apress, 2014. — https://git-scm.com/book",
        "5. Halstead M.H. Elements of Software Science. — Elsevier, 1977. — 127 p.",
        "6. Gamma E., Helm R., Johnson R., Vlissides J. Design Patterns: Elements of Reusable Object-Oriented Software. — Addison-Wesley, 1994.",
        "7. FastAPI & Python Documentation. — https://fastapi.tiangolo.com , https://docs.python.org/3/",
    ]
    for r in refs:
        add_p(doc, r, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=6)

    # =========================================================================
    # ILOVALAR
    # =========================================================================
    add_heading_uz(doc, "ILOVALAR. Himoya savollariga qisqacha tayyorgarlik qaydnomasi", level=1, page_break_before=True)
    qa = [
        ["1. Qanday muammoni hal qildingiz va qanday bildingiz?", "Ko‘ngillilar tadbirlarda Telegram guruh/Excel tufayli kelmay qolishi (~30%), vaqt to‘qnashuvi va hisobot kechikishi muammosini; talabalar va tadbir tashkilotchilari bilan intervyudan aniqlandi."],
        ["2. Nega aynan Scrum (Agile) modelini tanladingiz?", "Har tadbirdan keyin yangi talablar (Yangiliklar, Planlar, Excel import) qo‘shilishi sababli 2 haftalik sprintlarda tez natija chiqarish va moslashish uchun."],
        ["3. Reja va haqiqat orasida eng katta farq qayerda bo‘ldi?", "3-haftada (+2 soat) Excel/CSV import ustunlarini o‘zbek/ingliz formatlariga moslash va Telegram bot simulyatorini ulashda."],
        ["4. Fikrdan oldin o‘ylamagan qanday talab chiqdi?", "Import qilinadigan fayllarda o‘zbekcha ustun nomlari va CSV formula injection (=, +) dan himoya qilish talabi."],
        ["5. Sinf diagrammasidagi bitta bog‘liqlikni tushuntiring.", "Event va Shift orasida kompozitsiya (1..*): tadbir o‘chirilsa unga tegishli smenalar ham ON DELETE CASCADE bilan birga o‘chiriladi."],
        ["6. Foydalanuvchi sinovida nima tuzatildi?", "Sig‘imi to‘lgan rolda tugma rangi va yozuvi «Kutish ro‘yxatiga yozilish»ga o‘zgartirildi hamda Telegram simulyatori Auth sahifasiga qo‘shildi."],
        ["7. Git da eski versiyaga qanday qaytasiz?", "git log --oneline orqali commit hashni topib, xavfsiz tarzda git revert <hash> (yoki yangi branchda git checkout <hash>) bajariladi."],
        ["8. Kod ko‘rigida qanday xato topildi?", "@app.on_event('startup') ogohlantirishi topilib lifespan ga o‘tkazildi va CSV kataklarini tozalash qo‘shildi."],
        ["9. Qaysi xavfsizlik xavfini qanday bartaraf etdingiz?", "Parolni PBKDF2+salt bilan xeshlash, 5 xato urinishda 15 daq bloklash, IDOR tekshiruvi va QR tokenni HMAC-SHA256 bilan imzolash orqali."],
        ["10. Chegaraviy test qanday xatoni tasdiqladi?", "9 xonali va 14 xonali telefon raqamlar chegarasi hamda tutash smena (13:00–16:00) to‘qnashmasligini aniq tasdiqladi."],
        ["11. Halstead V va V(G)=2 nimani bildiradi?", "V — dastur matnining bitlardagi axborot hajmi (verify_password da 247.76 bit); V(G)=2 esa funksiyada 1 ta tarmoqlanish va kamida 2 ta mustaqil test yo‘li borligini bildiradi."],
        ["12. Qaysi xavf haqiqatda yuz berdi?", "Telegram tokenisiz ishlash holati va TestClient lifespan initsializatsiyasi muammosi yuz berib, outbox hamda context-manager bilan yechildi."],
        ["13. Yana bir yil yuritsangiz nimani o‘zgartirasiz?", "PostgreSQL ga o‘tish, brauzer kamerasi orqali jonli QR skaner, interaktiv xarita, sertifikatlar va CI/CD."],
    ]
    add_table(doc, ["Namuna savol", "Qisqa muhandislik javobi"], qa, col_widths_cm=[5.8, 10.7], font_size=11)

    OUT_COPY.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_MAIN))
    doc.save(str(OUT_COPY))
    print("Yaratildi:", OUT_MAIN, "va", OUT_COPY)


if __name__ == "__main__":
    build()
