"""Hasharchi FastAPI veb-ilovasi: rollarga mos alohida interfeyslar va tadbir portali."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
import threading
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.bot import handle_telegram_update, start_polling_in_background
from app.config import settings
from app.database import db_session, init_db
from app.patterns import dispatch_outbox, generate_certificate_pdf
from app.security import create_session_token, decode_session_token, today_date_iso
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
    delete_department,
    export_event_table,
    generate_qr_png_bytes,
    get_volunteer_public_profile,
    import_event_table,
    is_event_founder_or_admin,
    is_event_manager,
    issue_certificate,
    issue_otp,
    join_by_invite_code,
    join_event,
    lead_tick_attendance,
    list_public_events,
    register_organizer,
    register_volunteer,
    send_event_message,
    set_event_status,
    toggle_event_plan,
    toggle_event_qr,
    toggle_event_visibility,
    update_department,
    update_event_welcome_message,
    verify_otp,
    volunteer_qr_checkin,
)


TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _start_render_keepalive() -> threading.Event | None:
    """Render.com muhitida har 10 daqiqada /health ga so'rov yuborib serverni uyg'oq ushlab turadi."""
    ext_url = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if not ext_url or os.getenv("PYTEST_CURRENT_TEST"):
        return None
    stop_ev = threading.Event()

    def _loop() -> None:
        while not stop_ev.wait(600):
            try:
                httpx.get(f"{ext_url}/health", timeout=10.0)
            except Exception:
                pass

    threading.Thread(target=_loop, daemon=True, name="render-keepalive").start()
    return stop_ev


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    stop_ev = start_polling_in_background()
    keepalive_ev = _start_render_keepalive()
    try:
        yield
    finally:
        if stop_ev is not None:
            stop_ev.set()
        if keepalive_ev is not None:
            keepalive_ev.set()


app = FastAPI(title="Hasharchi", version="2.0.0", lifespan=lifespan)


def _current_user(request: Request) -> dict[str, Any] | None:
    token = request.cookies.get("hasharchi_session", "")
    data = decode_session_token(token)
    if not data:
        return None
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (data["uid"],)).fetchone()
        if not row or row["is_blocked"]:
            return None
        return dict(row)


def _redirect(url: str, msg: str = "", err: str = "") -> RedirectResponse:
    params = []
    if msg:
        params.append(f"msg={quote(msg)}")
    if err:
        params.append(f"err={quote(err)}")
    sep = "&" if "?" in url else "?"
    target = f"{url}{sep}{'&'.join(params)}" if params else url
    return RedirectResponse(url=target, status_code=303)


def _ctx(request: Request, user: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
    return {
        "request": request,
        "user": user,
        "msg": request.query_params.get("msg", ""),
        "err": request.query_params.get("err", ""),
        "bot_username": settings.telegram_bot_username,
        **extra,
    }


def _home_for_role(role: str) -> str:
    if role == "admin":
        return "/admin"
    if role == "organizer":
        return "/organizer"
    return "/me"


# =============================================================================
# 1. OMMAVIY SAHIFALAR VA VOLONTYOR PUBLIC PORTFOLIOSI
# =============================================================================

@app.get("/", response_class=HTMLResponse)
def home_page(request: Request):
    user = _current_user(request)
    with db_session() as conn:
        stats = {
            "events": conn.execute("SELECT COUNT(*) FROM events WHERE approval_status = 'approved' AND status = 'active' AND is_public = 1").fetchone()[0],
            "volunteers": conn.execute("SELECT COUNT(*) FROM users WHERE role = 'volunteer' AND is_verified = 1 AND is_blocked = 0").fetchone()[0],
            "orgs": conn.execute("SELECT COUNT(*) FROM users WHERE role = 'organizer' AND organizer_status = 'approved'").fetchone()[0],
        }
    return templates.TemplateResponse(request, "index.html", _ctx(request, user, stats=stats))


@app.get("/events", response_class=HTMLResponse)
def events_list_page(request: Request, city: str = "", category: str = "", q: str = ""):
    user = _current_user(request)
    with db_session() as conn:
        events = list_public_events(conn, city=city, category=category, query=q)
    return templates.TemplateResponse(
        request,
        "events_list.html",
        _ctx(request, user, events=events, city=city, category=category, q=q),
    )


@app.get("/volunteers", response_class=HTMLResponse)
def volunteers_list_page(request: Request, q: str = "", district: str = ""):
    user = _current_user(request)
    sql = """
        SELECT u.id, u.full_name, u.district, u.skills, u.languages,
               (SELECT COUNT(*) FROM certificates c WHERE c.user_id = u.id) AS cert_count,
               COALESCE((SELECT SUM(ar.worked_hours) FROM attendance_records ar WHERE ar.user_id = u.id), 0) AS total_hours
        FROM users u
        WHERE u.role = 'volunteer' AND u.is_verified = 1 AND u.is_blocked = 0 AND u.is_public_profile = 1
    """
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        sql += " AND (LOWER(u.full_name) LIKE LOWER(?) OR LOWER(u.skills) LIKE LOWER(?) OR LOWER(u.languages) LIKE LOWER(?))"
        params.extend([like, like, like])
    if district.strip():
        sql += " AND LOWER(u.district) LIKE LOWER(?)"
        params.append(f"%{district.strip()}%")
    sql += " ORDER BY cert_count DESC, total_hours DESC, u.id DESC"
    with db_session() as conn:
        volunteers = [dict(r) for r in conn.execute(sql, params).fetchall()]
    return templates.TemplateResponse(
        request,
        "volunteers_list.html",
        _ctx(request, user, volunteers=volunteers, q=q, district=district),
    )


@app.get("/volunteers/{user_id}", response_class=HTMLResponse)
def volunteer_public_page(request: Request, user_id: int):
    user = _current_user(request)
    with db_session() as conn:
        profile = get_volunteer_public_profile(conn, user_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Volontyor topilmadi")
        if not profile["volunteer"]["is_public_profile"] and (not user or (user["id"] != user_id and user["role"] != "admin")):
            raise HTTPException(status_code=403, detail="Bu profil yopiq")
    return templates.TemplateResponse(request, "volunteer_public.html", _ctx(request, user, **profile))


# =============================================================================
# 2. MINIMAL 2-QADAMLI KIRISH VA RO'YXATDAN O'TISH
# =============================================================================

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    user = _current_user(request)
    return templates.TemplateResponse(request, "login.html", _ctx(request, user, next_url=request.query_params.get("next", "")))


@app.post("/login")
def login_action(phone: str = Form(...), password: str = Form(...), next_url: str = Form("")):
    with db_session() as conn:
        try:
            user = authenticate_user(conn, phone, password)
            token = create_session_token(user["id"], user["role"])
            dest = next_url.strip() if next_url.strip().startswith("/") else _home_for_role(user["role"])
            resp = _redirect(dest, msg=f"Xush kelibsiz, {user['full_name']}!")
            resp.set_cookie("hasharchi_session", token, httponly=True, samesite="lax")
            return resp
        except (BusinessError, PermissionDeniedError, ValueError) as exc:
            return _redirect("/login", err=str(exc))


@app.get("/register", response_class=HTMLResponse)
def register_volunteer_page(request: Request):
    user = _current_user(request)
    return templates.TemplateResponse(request, "register_volunteer.html", _ctx(request, user))


@app.post("/register")
def register_volunteer_action(full_name: str = Form(...), phone: str = Form(...), password: str = Form(...)):
    with db_session() as conn:
        try:
            res = register_volunteer(conn, full_name, phone, password)
            return _redirect(
                f"/verify-otp?phone={quote(res['phone'])}",
                msg="1-qadam yakunlandi. Telegram botga kirib raqamni ulang va kelgan kodni kiriting.",
            )
        except (BusinessError, ValueError) as exc:
            return _redirect("/register", err=str(exc))


@app.get("/organizer/register", response_class=HTMLResponse)
def register_organizer_page(request: Request):
    user = _current_user(request)
    return templates.TemplateResponse(request, "register_organizer.html", _ctx(request, user))


@app.post("/organizer/register")
async def register_organizer_action(
    full_name: str = Form(...),
    company_name: str = Form(...),
    phone: str = Form(...),
    password: str = Form(...),
    doc_file: UploadFile | None = File(None),
):
    raw = await doc_file.read() if (doc_file and doc_file.filename) else b""
    fname = doc_file.filename if (doc_file and doc_file.filename and raw) else ""
    with db_session() as conn:
        try:
            res = register_organizer(conn, full_name, company_name, phone, password, fname, raw)
            return _redirect(
                f"/verify-otp?phone={quote(res['phone'])}",
                msg="Ariza qabul qilindi. Telegram botdan kodni tasdiqlang; so'ngra administrator arizangizni ko'rib chiqadi.",
            )
        except (BusinessError, ValueError) as exc:
            return _redirect("/organizer/register", err=str(exc))


@app.get("/verify-otp", response_class=HTMLResponse)
def verify_otp_page(request: Request):
    user = _current_user(request)
    return templates.TemplateResponse(request, "verify_otp.html", _ctx(request, user, phone=request.query_params.get("phone", "")))


@app.post("/verify-otp")
def verify_otp_action(phone: str = Form(...), code: str = Form(...)):
    with db_session() as conn:
        try:
            user = verify_otp(conn, phone, code)
            token = create_session_token(user["id"], user["role"])
            resp = _redirect(_home_for_role(user["role"]), msg="Telefon raqamingiz tasdiqlandi!")
            resp.set_cookie("hasharchi_session", token, httponly=True, samesite="lax")
            return resp
        except (BusinessError, ValueError) as exc:
            return _redirect(f"/verify-otp?phone={quote(phone)}", err=str(exc))


@app.post("/resend-otp")
def resend_otp_action(phone: str = Form(...)):
    with db_session() as conn:
        try:
            issue_otp(conn, phone)
            return _redirect(f"/verify-otp?phone={quote(phone)}", msg="Yangi tasdiqlash kodi Telegram botga yuborildi.")
        except (BusinessError, ValueError) as exc:
            return _redirect(f"/verify-otp?phone={quote(phone)}", err=str(exc))


@app.post("/logout")
def logout_action():
    resp = _redirect("/", msg="Tizimdan chiqdingiz.")
    resp.delete_cookie("hasharchi_session")
    return resp


# =============================================================================
# 3. VOLONTYOR PORTALI (/me) VA SERTIFIKAT PDF
# =============================================================================

@app.get("/me", response_class=HTMLResponse)
def volunteer_portal_page(request: Request):
    user = _current_user(request)
    if not user:
        return _redirect("/login", err="Avval tizimga kiring.")
    if user["role"] != "volunteer":
        return _redirect(_home_for_role(user["role"]))
    with db_session() as conn:
        profile = get_volunteer_public_profile(conn, user["id"])
    return templates.TemplateResponse(request, "volunteer_dashboard.html", _ctx(request, user, **profile))


@app.post("/me/profile")
def update_volunteer_profile(
    request: Request,
    full_name: str = Form(...),
    district: str = Form(""),
    languages: str = Form(""),
    skills: str = Form(""),
    bio: str = Form(""),
    external_certificates: str = Form(""),
    is_public_profile: str = Form(""),
):
    user = _current_user(request)
    if not user or user["role"] != "volunteer":
        return _redirect("/login", err="Huquq yetarli emas.")
    with db_session() as conn:
        conn.execute(
            """
            UPDATE users
            SET full_name = ?, district = ?, languages = ?, skills = ?, bio = ?, external_certificates = ?, is_public_profile = ?
            WHERE id = ?
            """,
            (
                full_name.strip() or user["full_name"],
                district.strip(),
                languages.strip(),
                skills.strip(),
                bio.strip(),
                external_certificates.strip(),
                1 if is_public_profile == "1" else 0,
                user["id"],
            ),
        )
    return _redirect("/me", msg="Volontyor portfoliosi yangilandi.")


@app.get("/certificates/{cert_id}/pdf")
def download_certificate_pdf(cert_id: int):
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT c.*, u.full_name AS volunteer_name, e.title AS event_title
            FROM certificates c
            JOIN users u ON u.id = c.user_id
            JOIN events e ON e.id = c.event_id
            WHERE c.id = ?
            """,
            (cert_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Sertifikat topilmadi")
    pdf_bytes = generate_certificate_pdf(
        row["volunteer_name"],
        row["event_title"],
        row["title"],
        row["cert_code"],
        row["hours_completed"],
        row["rating"],
        row["review_text"],
        row["issued_at"],
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{row["cert_code"]}.pdf"'},
    )


# =============================================================================
# 4. TASHKILOTCHI PORTALI (/organizer)
# =============================================================================

@app.get("/organizer", response_class=HTMLResponse)
def organizer_dashboard(request: Request):
    user = _current_user(request)
    if not user:
        return _redirect("/login", err="Tizimga kiring.")
    if user["role"] not in ("organizer", "admin"):
        return _redirect(_home_for_role(user["role"]))
    with db_session() as conn:
        events = [
            dict(r)
            for r in conn.execute(
                """
                SELECT e.*, (SELECT COUNT(*) FROM enrollments en WHERE en.event_id = e.id) AS member_count,
                       (SELECT COUNT(*) FROM departments d WHERE d.event_id = e.id) AS dept_count
                FROM events e WHERE e.organizer_id = ? ORDER BY e.id DESC
                """,
                (user["id"],),
            ).fetchall()
        ]
    return templates.TemplateResponse(request, "organizer_dashboard.html", _ctx(request, user, events=events))


@app.post("/organizer/events/create")
def organizer_create_event(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    city: str = Form("Toshkent"),
    address: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(""),
    description: str = Form(""),
    welcome_message: str = Form(""),
    qr_enabled: str = Form(""),
    is_public: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login", err="Avval tizimga kiring.")
    with db_session() as conn:
        try:
            res = create_event(
                conn, user, title, category, city, address, start_date, end_date, description,
                qr_enabled=(qr_enabled == "1"), is_public=(is_public == "1"), welcome_message=welcome_message,
            )
            msg = (
                "Tadbir yaratildi va faollashdi!"
                if res["approval_status"] == "approved"
                else "Tadbir yaratildi! Administrator tasdiqlaganidan so'ng volontyorlar uchun ochiladi."
            )
            return _redirect("/organizer", msg=msg)
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/organizer", err=str(exc))


# =============================================================================
# 5. ALOHIDA TADBIR PLATFORMASI / WORKSPACE (/events/{event_id} & /join/{code})
# =============================================================================

@app.get("/join/{invite_code}")
def join_via_invite(request: Request, invite_code: str):
    user = _current_user(request)
    if not user:
        return _redirect(f"/login?next=/join/{invite_code}", msg="Tadbirga qo'shilish uchun tizimga kiring.")
    with db_session() as conn:
        try:
            res = join_by_invite_code(conn, invite_code, user["id"])
            return _redirect(f"/events/{res['event']['id']}", msg=f"Siz maxsus havola orqali '{res['event']['title']}' tadbiriga biriktirildingiz!")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/", err=str(exc))


@app.get("/events/{event_id}", response_class=HTMLResponse)
def event_workspace_page(request: Request, event_id: int, tab: str = "overview", dept_id: str = "", work_date: str = ""):
    user = _current_user(request)
    selected_date = work_date.strip() or today_date_iso()
    dept_filter = int(dept_id) if dept_id.strip().isdigit() else None

    with db_session() as conn:
        ev_row = conn.execute(
            "SELECT e.*, u.full_name AS organizer_name, u.company_name FROM events e JOIN users u ON u.id = e.organizer_id WHERE e.id = ?",
            (event_id,),
        ).fetchone()
        if not ev_row:
            raise HTTPException(status_code=404, detail="Tadbir topilmadi")
        ev = dict(ev_row)

        founder = is_event_founder_or_admin(conn, event_id, user)
        manager = is_event_manager(conn, event_id, user)
        if ev["approval_status"] != "approved" and not founder:
            raise HTTPException(status_code=403, detail="Tadbir hali administrator tomonidan tasdiqlanmagan")

        my_enrollment = None
        if user:
            enr = conn.execute(
                """
                SELECT en.*, d.name AS dept_name, d.lead_user_id,
                       lu.full_name AS lead_name, lu.phone AS lead_phone, lu.telegram_username AS lead_tg
                FROM enrollments en
                LEFT JOIN departments d ON d.id = en.department_id
                LEFT JOIN users lu ON lu.id = d.lead_user_id
                WHERE en.event_id = ? AND en.user_id = ?
                """,
                (event_id, user["id"]),
            ).fetchone()
            my_enrollment = dict(enr) if enr else None

        if not ev["is_public"] and not founder and not my_enrollment:
            raise HTTPException(status_code=403, detail="Bu tadbir yopiq — faqat maxsus taklif havolasi orqali kirish mumkin")

        has_access = bool(founder or manager or my_enrollment)
        if not has_access:
            tab = "overview"
        elif tab == "tables" and not manager:
            tab = "overview"

        dept_count = conn.execute("SELECT COUNT(*) FROM departments WHERE event_id = ?", (event_id,)).fetchone()[0]
        member_count = conn.execute("SELECT COUNT(*) FROM enrollments WHERE event_id = ?", (event_id,)).fetchone()[0]

        departments = []
        members = []
        plans = []
        docs = []
        my_cert = None
        lead_dept_ids: set[int] = set()
        messages = []

        if has_access:
            departments = [
                dict(d)
                for d in conn.execute(
                    """
                    SELECT d.*, u.full_name AS lead_name, u.phone AS lead_phone, u.telegram_username AS lead_tg,
                           (SELECT COUNT(*) FROM enrollments e WHERE e.department_id = d.id) AS member_count
                    FROM departments d LEFT JOIN users u ON u.id = d.lead_user_id
                    WHERE d.event_id = ? ORDER BY d.id
                    """,
                    (event_id,),
                ).fetchall()
            ]
            lead_dept_ids = {d["id"] for d in departments if user and d["lead_user_id"] == user["id"]}

            members_sql = """
                SELECT en.*, u.full_name, u.phone, u.district, d.name AS dept_name, d.lead_user_id,
                       ar.check_in_at, ar.check_out_at, ar.worked_hours, ar.method,
                       c.id AS cert_id, c.cert_code, c.rating, c.review_text
                FROM enrollments en
                JOIN users u ON u.id = en.user_id
                LEFT JOIN departments d ON d.id = en.department_id
                LEFT JOIN attendance_records ar ON ar.event_id = en.event_id AND ar.user_id = en.user_id AND ar.work_date = ?
                LEFT JOIN certificates c ON c.event_id = en.event_id AND c.user_id = en.user_id
                WHERE en.event_id = ?
            """
            m_params: list[Any] = [selected_date, event_id]
            if dept_filter:
                members_sql += " AND en.department_id = ?"
                m_params.append(dept_filter)
            members_sql += " ORDER BY dept_name ASC, u.full_name ASC"
            all_members = [dict(m) for m in conn.execute(members_sql, m_params).fetchall()]
            members = (
                [m for m in all_members if user and m["user_id"] == user["id"]]
                if (tab == "attendance" and not manager)
                else all_members
            )

            plans = [
                dict(p)
                for p in conn.execute("SELECT * FROM event_plans WHERE event_id = ? ORDER BY is_done ASC, due_date ASC", (event_id,)).fetchall()
            ]
            if manager:
                docs = [
                    dict(doc)
                    for doc in conn.execute(
                        "SELECT d.*, u.full_name AS uploader_name FROM documents d JOIN users u ON u.id = d.uploaded_by WHERE d.event_id = ? ORDER BY d.id DESC",
                        (event_id,),
                    ).fetchall()
                ]
            if user:
                c_row = conn.execute("SELECT * FROM certificates WHERE event_id = ? AND user_id = ?", (event_id, user["id"])).fetchone()
                my_cert = dict(c_row) if c_row else None

            if founder:
                messages = [
                    dict(m)
                    for m in conn.execute(
                        """
                        SELECT m.*, u.full_name AS sender_name, COALESCE(d.name, 'Barcha bo''limlar') AS dept_name
                        FROM event_messages m
                        JOIN users u ON u.id = m.sender_id
                        LEFT JOIN departments d ON d.id = m.department_id
                        WHERE m.event_id = ? ORDER BY m.id DESC
                        """,
                        (event_id,),
                    ).fetchall()
                ]
            elif my_enrollment:
                messages = [
                    dict(m)
                    for m in conn.execute(
                        """
                        SELECT m.*, u.full_name AS sender_name, COALESCE(d.name, 'Barcha bo''limlar') AS dept_name
                        FROM event_messages m
                        JOIN users u ON u.id = m.sender_id
                        LEFT JOIN departments d ON d.id = m.department_id
                        WHERE m.event_id = ? AND (m.department_id IS NULL OR m.department_id = ?)
                        ORDER BY m.id DESC
                        """,
                        (event_id, my_enrollment["department_id"]),
                    ).fetchall()
                ]

    return templates.TemplateResponse(
        request,
        "event_workspace.html",
        _ctx(
            request,
            user,
            event=ev,
            tab=tab,
            founder=founder,
            manager=manager,
            has_access=has_access,
            dept_count=dept_count,
            member_count=member_count,
            my_enrollment=my_enrollment,
            departments=departments,
            members=members,
            plans=plans,
            docs=docs,
            my_cert=my_cert,
            messages=messages,
            selected_date=selected_date,
            dept_filter=dept_filter,
            lead_dept_ids=lead_dept_ids,
        ),
    )


@app.post("/events/{event_id}/join")
def join_event_action(request: Request, event_id: int):
    user = _current_user(request)
    if not user:
        return _redirect(f"/login?next=/events/{event_id}", err="Qo'shilish uchun tizimga kiring.")
    with db_session() as conn:
        try:
            join_event(conn, event_id, user["id"], via="portal")
            return _redirect(f"/events/{event_id}", msg="Tadbirga muvaffaqiyatli qo'shildingiz!")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}", err=str(exc))


@app.post("/events/{event_id}/departments/create")
def event_create_dept(
    request: Request,
    event_id: int,
    name: str = Form(...),
    location: str = Form(""),
    capacity: int = Form(10),
    description: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            create_department(conn, event_id, user, name, location, capacity, description)
            return _redirect(f"/events/{event_id}?tab=departments", msg="Bo'lim yaratildi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=departments", err=str(exc))


@app.post("/events/{event_id}/departments/{dept_id}/update")
def event_update_dept(
    request: Request,
    event_id: int,
    dept_id: int,
    name: str = Form(...),
    location: str = Form(""),
    capacity: int = Form(10),
    description: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            update_department(conn, event_id, dept_id, user, name, location, capacity, description)
            return _redirect(f"/events/{event_id}?tab=departments", msg="Bo'lim yangilandi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=departments", err=str(exc))


@app.post("/events/{event_id}/departments/{dept_id}/delete")
def event_delete_dept(request: Request, event_id: int, dept_id: int):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            delete_department(conn, event_id, dept_id, user)
            return _redirect(f"/events/{event_id}?tab=departments", msg="Bo'lim o'chirildi.")
        except PermissionDeniedError as exc:
            return _redirect(f"/events/{event_id}?tab=departments", err=str(exc))


@app.post("/events/{event_id}/members/assign")
def event_assign_member(
    request: Request,
    event_id: int,
    member_user_id: int = Form(...),
    department_id: int = Form(...),
    assigned_role: str = Form("Volontyor"),
    make_lead: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            assign_member_to_department(conn, event_id, user, member_user_id, department_id, assigned_role, make_lead=(make_lead == "1"))
            return _redirect(f"/events/{event_id}?tab=departments", msg="Volontyor bo'limga biriktirildi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=departments", err=str(exc))


@app.post("/events/{event_id}/qr/toggle")
def event_toggle_qr(request: Request, event_id: int, enabled: str = Form("0")):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            toggle_event_qr(conn, event_id, user, enabled == "1")
            return _redirect(f"/events/{event_id}?tab=attendance", msg="QR davomat holati yangilandi.")
        except PermissionDeniedError as exc:
            return _redirect(f"/events/{event_id}?tab=attendance", err=str(exc))


@app.post("/events/{event_id}/visibility/toggle")
def event_toggle_visibility(request: Request, event_id: int, is_public: str = Form("1")):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            toggle_event_visibility(conn, event_id, user, is_public == "1")
            label = "ochiq (ommaviy ro'yxatda ko'rinadi)" if is_public == "1" else "yopiq (faqat taklif havolasi orqali)"
            return _redirect(f"/events/{event_id}", msg=f"Tadbir holati: {label}.")
        except PermissionDeniedError as exc:
            return _redirect(f"/events/{event_id}", err=str(exc))


@app.post("/events/{event_id}/status")
def event_set_status_action(request: Request, event_id: int, new_status: str = Form(...)):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            set_event_status(conn, event_id, user, new_status)
            msg = "Tadbir yakunlandi! Endi yangi a'zolar qo'shilmaydi, lekin sertifikat va jadvallar ochiq." if new_status == "completed" else "Tadbir qayta faollashtirildi."
            return _redirect(f"/events/{event_id}", msg=msg)
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}", err=str(exc))


@app.post("/events/{event_id}/welcome-message")
def event_save_welcome_message(request: Request, event_id: int, welcome_message: str = Form("")):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            update_event_welcome_message(conn, event_id, user, welcome_message)
            return _redirect(f"/events/{event_id}?tab=overview", msg="Avtomatik kutib olish xabari saqlandi.")
        except PermissionDeniedError as exc:
            return _redirect(f"/events/{event_id}?tab=overview", err=str(exc))


@app.post("/events/{event_id}/messages/send")
def event_send_message_action(
    request: Request,
    event_id: int,
    body: str = Form(...),
    department_id: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    did = int(department_id) if department_id.strip().isdigit() else None
    with db_session() as conn:
        try:
            res = send_event_message(conn, event_id, user, body, department_id=did)
            return _redirect(
                f"/events/{event_id}?tab=messages",
                msg=f"Xabar '{res['department_name']}' uchun yuborildi ({res['recipient_count']} volontyor).",
            )
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=messages", err=str(exc))


@app.get("/events/{event_id}/qr.png")
def event_qr_png(event_id: int):
    with db_session() as conn:
        ev = conn.execute("SELECT qr_enabled, qr_secret_token FROM events WHERE id = ?", (event_id,)).fetchone()
        if not ev or not ev["qr_enabled"] or not ev["qr_secret_token"]:
            raise HTTPException(status_code=404, detail="QR davomat yoqilmagan")
    return Response(content=generate_qr_png_bytes(ev["qr_secret_token"]), media_type="image/png")


@app.post("/events/{event_id}/attendance/qr-scan")
def event_volunteer_qr_scan(
    request: Request,
    event_id: int,
    scanned_token: str = Form(...),
    action: str = Form("check_in"),
    work_date: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            res = volunteer_qr_checkin(conn, event_id, user, scanned_token, action, work_date or None)
            return _redirect(f"/events/{event_id}?tab=attendance", msg=f"QR davomat saqlandi ({action}, soat: {res['worked_hours']}).")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=attendance", err=str(exc))


@app.post("/events/{event_id}/attendance/tick")
def event_lead_tick(
    request: Request,
    event_id: int,
    target_user_id: int = Form(...),
    action: str = Form(...),
    work_date: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            res = lead_tick_attendance(conn, event_id, user, target_user_id, action, work_date or None)
            return _redirect(f"/events/{event_id}?tab=attendance&work_date={quote(work_date)}", msg=f"Davomat belgilandi (soat: {res['worked_hours']}).")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=attendance", err=str(exc))


@app.post("/events/{event_id}/plans/add")
def event_plan_add(request: Request, event_id: int, title: str = Form(...), due_date: str = Form(""), dept_name: str = Form("Umumiy")):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            add_event_plan(conn, event_id, user, title, due_date, dept_name)
            return _redirect(f"/events/{event_id}?tab=plans", msg="Reja bandi qo'shildi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=plans", err=str(exc))


@app.post("/events/{event_id}/plans/{plan_id}/toggle")
def event_plan_toggle(request: Request, event_id: int, plan_id: int):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            toggle_event_plan(conn, event_id, plan_id, user)
            return _redirect(f"/events/{event_id}?tab=plans", msg="Reja holati yangilandi.")
        except PermissionDeniedError as exc:
            return _redirect(f"/events/{event_id}?tab=plans", err=str(exc))


@app.post("/events/{event_id}/certificates/issue")
def event_issue_certificate(
    request: Request,
    event_id: int,
    volunteer_id: int = Form(...),
    title: str = Form("Faol ko'ngillilik sertifikati"),
    rating: int = Form(5),
    review_text: str = Form(""),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    with db_session() as conn:
        try:
            res = issue_certificate(conn, event_id, user, volunteer_id, title, rating, review_text)
            return _redirect(f"/events/{event_id}?tab=certificates", msg=f"Sertifikat berildi ({res['cert_code']}).")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}?tab=certificates", err=str(exc))


@app.get("/events/{event_id}/export/{dataset}/{fmt}")
def event_export_route(request: Request, event_id: int, dataset: str, fmt: str, dept_id: str = ""):
    user = _current_user(request)
    with db_session() as conn:
        if not is_event_manager(conn, event_id, user):
            raise HTTPException(status_code=403, detail="Jadvalni eksport qilish huquqi yo'q")
        did = int(dept_id) if dept_id.strip().isdigit() else None
        try:
            data, ctype, fname = export_event_table(conn, event_id, dataset, fmt, department_id=did)
        except (BusinessError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=data, media_type=ctype, headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/events/{event_id}/import")
async def event_import_route(
    request: Request,
    event_id: int,
    target: str = Form("departments"),
    doc_title: str = Form(""),
    file: UploadFile = File(...),
):
    user = _current_user(request)
    if not user:
        return _redirect("/login")
    raw = await file.read()
    with db_session() as conn:
        try:
            res = import_event_table(conn, event_id, user, file.filename or "upload.csv", raw, target, doc_title)
            return _redirect(f"/events/{event_id}?tab=tables", msg=f"Import: {res['imported']}/{res['total_rows']} qator yuklandi.")
        except (BusinessError, PermissionDeniedError, ValueError) as exc:
            return _redirect(f"/events/{event_id}?tab=tables", err=str(exc))


# =============================================================================
# 6. ALOHIDA ADMINISTRATOR BOSHQARUV MARKAZI (/admin)
# =============================================================================

@app.get("/admin", response_class=HTMLResponse)
def admin_panel_page(request: Request, section: str = "organizers"):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/login", err="Administrator sifatida tizimga kiring.")
    with db_session() as conn:
        pending_orgs = [
            dict(r) for r in conn.execute("SELECT * FROM users WHERE role = 'organizer' ORDER BY CASE organizer_status WHEN 'pending' THEN 0 ELSE 1 END, id DESC").fetchall()
        ]
        events = [
            dict(e)
            for e in conn.execute(
                """
                SELECT e.*, u.full_name AS organizer_name, u.company_name
                FROM events e JOIN users u ON u.id = e.organizer_id
                ORDER BY CASE e.approval_status WHEN 'pending' THEN 0 ELSE 1 END, e.id DESC
                """
            ).fetchall()
        ]
        all_users = [dict(u) for u in conn.execute("SELECT * FROM users ORDER BY role, id DESC").fetchall()]
        outbox = [dict(o) for o in conn.execute("SELECT * FROM notification_outbox ORDER BY id DESC LIMIT 20").fetchall()]
        logs = [dict(l) for l in conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 20").fetchall()]
        counts = {
            "pending_orgs": sum(1 for o in pending_orgs if o["organizer_status"] == "pending"),
            "pending_events": sum(1 for e in events if e["approval_status"] == "pending"),
            "users": len(all_users),
            "admins": sum(1 for u in all_users if u["role"] == "admin"),
        }
    return templates.TemplateResponse(
        request,
        "admin_panel.html",
        _ctx(request, user, section=section, pending_orgs=pending_orgs, events=events, all_users=all_users, outbox=outbox, logs=logs, counts=counts),
    )


@app.get("/admin/organizers/{target_id}/doc")
def admin_download_org_doc(request: Request, target_id: int):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Faqat administrator ko'rishi mumkin")
    with db_session() as conn:
        row = conn.execute("SELECT verification_doc_path, verification_doc_name FROM users WHERE id = ?", (target_id,)).fetchone()
        if not row or not row["verification_doc_path"] or not Path(row["verification_doc_path"]).exists():
            raise HTTPException(status_code=404, detail="Hujjat topilmadi")
        return FileResponse(row["verification_doc_path"], filename=row["verification_doc_name"] or "document")


@app.post("/admin/organizers/{target_id}/review")
def admin_org_review_action(request: Request, target_id: int, decision: str = Form(...)):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/login")
    with db_session() as conn:
        try:
            admin_review_organizer(conn, user, target_id, decision)
            return _redirect("/admin?section=organizers", msg="Tashkilotchi holati yangilandi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/admin?section=organizers", err=str(exc))


@app.post("/admin/events/{event_id}/review")
def admin_event_review_action(request: Request, event_id: int, decision: str = Form(...), note: str = Form("")):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/login")
    with db_session() as conn:
        try:
            admin_review_event(conn, user, event_id, decision, note)
            return _redirect("/admin?section=events", msg="Tadbir holati yangilandi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/admin?section=events", err=str(exc))


@app.post("/admin/admins/create")
def admin_create_admin_action(request: Request, full_name: str = Form(...), phone: str = Form(...), password: str = Form(...)):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/login")
    with db_session() as conn:
        try:
            create_sub_admin(conn, user, full_name, phone, password)
            return _redirect("/admin?section=users", msg="Yangi administrator yaratildi.")
        except (BusinessError, PermissionDeniedError, ValueError) as exc:
            return _redirect("/admin?section=users", err=str(exc))


@app.post("/admin/users/{target_id}/toggle-block")
def admin_toggle_block_action(request: Request, target_id: int):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/login")
    with db_session() as conn:
        row = conn.execute("SELECT id, is_blocked FROM users WHERE id = ?", (target_id,)).fetchone()
        if row and row["id"] != user["id"]:
            conn.execute("UPDATE users SET is_blocked = ? WHERE id = ?", (0 if row["is_blocked"] else 1, target_id))
    return _redirect("/admin?section=users", msg="Foydalanuvchi holati o'zgartirildi.")


# =============================================================================
# 7. TELEGRAM BOT WEBHOOK & HEALTH
# =============================================================================

@app.post("/api/telegram/webhook")
async def telegram_webhook(request: Request):
    payload = await request.json()
    with db_session() as conn:
        result = handle_telegram_update(conn, payload)
        dispatch_outbox(conn)
    return JSONResponse(result)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "hasharchi"}
