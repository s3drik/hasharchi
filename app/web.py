"""Hasharchi FastAPI veb-ilovasi va HTML/API endpointlari."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.database import db_session, init_db
from app.patterns import dispatch_outbox
from app.security import create_session_token, decode_session_token
from app.services import (
    BusinessError,
    PermissionDeniedError,
    apply_for_role,
    authenticate_user,
    cancel_application,
    cancel_event,
    create_event,
    create_news,
    create_plan,
    export_dataset,
    generate_qr_png_bytes,
    get_event_detail,
    import_dataset,
    issue_otp,
    list_documents,
    list_events,
    list_news,
    list_plans,
    register_user,
    review_application,
    scan_qr_attendance,
    toggle_plan_task,
    verify_otp,
)
from app.bot import handle_telegram_update


TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Hasharchi", version="1.0.0", lifespan=lifespan)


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
    target = f"{url}?{'&'.join(params)}" if params else url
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


@app.get("/", response_class=HTMLResponse)
def home_page(request: Request, district: str = "", category: str = "", q: str = ""):
    user = _current_user(request)
    with db_session() as conn:
        events = list_events(conn, district=district, category=category, query=q)
        news_items = list_news(conn)[:3]
        stats = {
            "events": conn.execute("SELECT COUNT(*) FROM events WHERE status = 'active'").fetchone()[0],
            "volunteers": conn.execute("SELECT COUNT(*) FROM users WHERE role = 'volunteer'").fetchone()[0],
            "hours": round(conn.execute("SELECT COALESCE(SUM(worked_hours), 0) FROM applications").fetchone()[0], 1),
        }
    return templates.TemplateResponse(
        request,
        "index.html",
        _ctx(request, user, events=events, news_items=news_items, stats=stats, district=district, category=category, q=q),
    )


@app.get("/events/{event_id}", response_class=HTMLResponse)
def event_detail_page(request: Request, event_id: int):
    user = _current_user(request)
    with db_session() as conn:
        event = get_event_detail(conn, event_id)
        if not event:
            raise HTTPException(status_code=404, detail="Tadbir topilmadi")
        my_apps = {}
        if user:
            rows = conn.execute(
                "SELECT shift_id, status FROM applications WHERE user_id = ? AND event_id = ? AND status != 'cancelled'",
                (user["id"], event_id),
            ).fetchall()
            my_apps = {r["shift_id"]: r["status"] for r in rows}
    return templates.TemplateResponse(
        request,
        "event_detail.html",
        _ctx(request, user, event=event, my_apps=my_apps),
    )


@app.post("/roles/{role_id}/apply")
def apply_role_action(request: Request, role_id: int, event_id: int = Form(...)):
    user = _current_user(request)
    if not user:
        return _redirect("/auth", err="Tadbirga yozilish uchun avval tizimga kiring.")
    with db_session() as conn:
        try:
            res = apply_for_role(conn, user["id"], role_id)
            label = "kutish ro'yxatiga qo'shildingiz" if res["status"] == "waitlist" else "ariza yuborildi"
            return _redirect(f"/events/{event_id}", msg=f"Muvaffaqiyatli {label}!")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect(f"/events/{event_id}", err=str(exc))


@app.post("/applications/{app_id}/cancel")
def cancel_app_action(request: Request, app_id: int):
    user = _current_user(request)
    if not user:
        return _redirect("/auth", err="Avval tizimga kiring.")
    with db_session() as conn:
        try:
            cancel_application(conn, app_id, user)
            return _redirect("/profile", msg="Ariza bekor qilindi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/profile", err=str(exc))


@app.get("/auth", response_class=HTMLResponse)
def auth_page(request: Request):
    user = _current_user(request)
    return templates.TemplateResponse(
        request,
        "auth.html",
        _ctx(request, user, phone_hint=request.query_params.get("phone", "")),
    )


@app.post("/auth/register")
def register_action(
    full_name: str = Form(...),
    phone: str = Form(...),
    password: str = Form(...),
    role: str = Form("volunteer"),
    district: str = Form("Chilonzor"),
    skills: str = Form(""),
):
    with db_session() as conn:
        try:
            res = register_user(conn, full_name, phone, password, role=role, district=district, skills=skills)
            return _redirect(
                "/auth",
                msg=f"Ro'yxatdan o'tildi! Telegram botga kod yuborildi (demo kod: {res['otp_code']}). Quyida tasdiqlang.",
            )
        except (BusinessError, ValueError) as exc:
            return _redirect("/auth", err=str(exc))


@app.post("/auth/verify-otp")
def verify_otp_action(phone: str = Form(...), code: str = Form(...)):
    with db_session() as conn:
        try:
            user = verify_otp(conn, phone, code)
            token = create_session_token(user["id"], user["role"])
            resp = _redirect("/profile", msg="Telefon raqamingiz tasdiqlandi va tizimga kirdingiz!")
            resp.set_cookie("hasharchi_session", token, httponly=True, samesite="lax")
            return resp
        except (BusinessError, ValueError) as exc:
            return _redirect("/auth", err=str(exc))


@app.post("/auth/resend-otp")
def resend_otp_action(phone: str = Form(...)):
    with db_session() as conn:
        try:
            code = issue_otp(conn, phone)
            return _redirect("/auth", msg=f"Yangi tasdiqlash kodi yuborildi (demo kod: {code}).")
        except (BusinessError, ValueError) as exc:
            return _redirect("/auth", err=str(exc))


@app.post("/auth/login")
def login_action(phone: str = Form(...), password: str = Form(...)):
    with db_session() as conn:
        try:
            user = authenticate_user(conn, phone, password)
            token = create_session_token(user["id"], user["role"])
            resp = _redirect("/profile", msg=f"Xush kelibsiz, {user['full_name']}!")
            resp.set_cookie("hasharchi_session", token, httponly=True, samesite="lax")
            return resp
        except (BusinessError, PermissionDeniedError, ValueError) as exc:
            return _redirect("/auth", err=str(exc))


@app.post("/auth/logout")
def logout_action():
    resp = _redirect("/", msg="Tizimdan chiqdingiz.")
    resp.delete_cookie("hasharchi_session")
    return resp


@app.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request):
    user = _current_user(request)
    if not user:
        return _redirect("/auth", err="Profilni ko'rish uchun tizimga kiring.")
    with db_session() as conn:
        apps = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.*, e.title AS event_title, e.event_date, e.address, s.title AS shift_title,
                       s.start_time, s.end_time, r.name AS role_name
                FROM applications a
                JOIN events e ON e.id = a.event_id
                JOIN shifts s ON s.id = a.shift_id
                JOIN roles r ON r.id = a.role_id
                WHERE a.user_id = ?
                ORDER BY a.id DESC
                """,
                (user["id"],),
            ).fetchall()
        ]
        total_hours = round(sum(a["worked_hours"] for a in apps), 2)
        notifications = [
            dict(n)
            for n in conn.execute(
                "SELECT * FROM notification_outbox WHERE user_id = ? ORDER BY id DESC LIMIT 10",
                (user["id"],),
            ).fetchall()
        ]
    return templates.TemplateResponse(
        request,
        "profile.html",
        _ctx(request, user, apps=apps, total_hours=total_hours, notifications=notifications),
    )


@app.post("/profile/update")
def profile_update_action(request: Request, full_name: str = Form(...), district: str = Form(...), skills: str = Form("")):
    user = _current_user(request)
    if not user:
        return _redirect("/auth", err="Avval tizimga kiring.")
    with db_session() as conn:
        conn.execute(
            "UPDATE users SET full_name = ?, district = ?, skills = ? WHERE id = ?",
            (full_name.strip() or user["full_name"], district.strip(), skills.strip(), user["id"]),
        )
    return _redirect("/profile", msg="Profil ma'lumotlari yangilandi.")


@app.get("/qr/{qr_token}.png")
def qr_image(qr_token: str):
    if not qr_token.startswith("HSH-"):
        raise HTTPException(status_code=400, detail="Noto'g'ri QR token")
    return Response(content=generate_qr_png_bytes(qr_token), media_type="image/png")


@app.get("/news", response_class=HTMLResponse)
def news_page(request: Request):
    user = _current_user(request)
    with db_session() as conn:
        news_items = list_news(conn)
        events = list_events(conn)
    return templates.TemplateResponse(request, "news.html", _ctx(request, user, news_items=news_items, events=events))


@app.post("/news/create")
def news_create_action(
    request: Request,
    title: str = Form(...),
    summary: str = Form(...),
    body: str = Form(""),
    category: str = Form("Yangilik"),
    event_id: str = Form(""),
):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/news", err="Yangilik qo'shish uchun tashkilotchi yoki admin huquqi kerak.")
    eid = int(event_id) if event_id.strip().isdigit() else None
    with db_session() as conn:
        try:
            create_news(conn, user["id"], title, summary, body, category=category, event_id=eid)
            return _redirect("/news", msg="Yangilik nashr qilindi va ko'ngillilarga navbatga qo'yildi!")
        except BusinessError as exc:
            return _redirect("/news", err=str(exc))


@app.get("/plans", response_class=HTMLResponse)
def plans_page(request: Request):
    user = _current_user(request)
    with db_session() as conn:
        plans = list_plans(conn)
        events = list_events(conn)
    return templates.TemplateResponse(request, "plans.html", _ctx(request, user, plans=plans, events=events))


@app.post("/plans/create")
def plan_create_action(
    request: Request,
    title: str = Form(...),
    plan_date: str = Form(...),
    district: str = Form("Chilonzor"),
    target_volunteers: int = Form(20),
    tasks_text: str = Form(""),
    event_id: str = Form(""),
):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/plans", err="Reja yaratish uchun tashkilotchi yoki admin huquqi kerak.")
    eid = int(event_id) if event_id.strip().isdigit() else None
    with db_session() as conn:
        try:
            create_plan(conn, user["id"], title, plan_date, district, target_volunteers, tasks_text, event_id=eid)
            return _redirect("/plans", msg="Yangi reja saqlandi!")
        except BusinessError as exc:
            return _redirect("/plans", err=str(exc))


@app.post("/plans/{plan_id}/toggle/{task_index}")
def plan_toggle_action(request: Request, plan_id: int, task_index: int):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/plans", err="Reja bandini o'zgartirish uchun tashkilotchi huquqi kerak.")
    with db_session() as conn:
        toggle_plan_task(conn, plan_id, task_index)
    return _redirect("/plans", msg="Reja holati yangilandi.")


@app.get("/documents", response_class=HTMLResponse)
def documents_page(request: Request):
    user = _current_user(request)
    with db_session() as conn:
        events = list_events(conn, include_all=True)
        documents = list_documents(conn)
        attendance_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.id, u.full_name, e.title AS event_title, r.name AS role_name,
                       a.status, a.check_in_at, a.check_out_at, a.worked_hours
                FROM applications a
                JOIN users u ON u.id = a.user_id
                JOIN events e ON e.id = a.event_id
                JOIN roles r ON r.id = a.role_id
                ORDER BY a.id DESC LIMIT 20
                """
            ).fetchall()
        ]
    return templates.TemplateResponse(
        request,
        "documents.html",
        _ctx(request, user, events=events, documents=documents, attendance_rows=attendance_rows),
    )


@app.get("/export/{dataset}/{fmt}")
def export_route(dataset: str, fmt: str):
    with db_session() as conn:
        try:
            data, content_type, filename = export_dataset(conn, dataset, fmt)
        except (BusinessError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/import")
async def import_route(
    request: Request,
    target: str = Form("events"),
    doc_title: str = Form(""),
    file: UploadFile = File(...),
):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/documents", err="Import qilish uchun tashkilotchi yoki admin sifatida kiring.")
    raw = await file.read()
    with db_session() as conn:
        try:
            res = import_dataset(conn, file.filename or "upload.csv", raw, target, user["id"], doc_title)
            msg = f"Import yakunlandi: {res['imported']}/{res['total_rows']} qator yuklandi."
            if res["errors"]:
                msg += f" Xatolar: {'; '.join(res['errors'][:2])}"
            return _redirect("/documents", msg=msg)
        except (BusinessError, ValueError) as exc:
            return _redirect("/documents", err=str(exc))


@app.get("/organizer", response_class=HTMLResponse)
def organizer_page(request: Request):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/auth", err="Tashkilotchi yoki admin bo'lib kiring.")
    with db_session() as conn:
        events = list_events(conn, include_all=True)
        apps = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.*, u.full_name, u.phone, e.title AS event_title, e.organizer_id,
                       s.title AS shift_title, r.name AS role_name
                FROM applications a
                JOIN users u ON u.id = a.user_id
                JOIN events e ON e.id = a.event_id
                JOIN shifts s ON s.id = a.shift_id
                JOIN roles r ON r.id = a.role_id
                ORDER BY a.id DESC
                """
            ).fetchall()
        ]
        if user["role"] != "admin":
            apps = [a for a in apps if a["organizer_id"] == user["id"]]
            events = [e for e in events if e["organizer_id"] == user["id"]]
        users_list = [dict(u) for u in conn.execute("SELECT * FROM users ORDER BY id").fetchall()] if user["role"] == "admin" else []
        outbox = [dict(o) for o in conn.execute("SELECT * FROM notification_outbox ORDER BY id DESC LIMIT 15").fetchall()]
    return templates.TemplateResponse(
        request,
        "organizer.html",
        _ctx(request, user, events=events, apps=apps, users_list=users_list, outbox=outbox),
    )


@app.post("/organizer/events/create")
def org_create_event(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    district: str = Form(...),
    address: str = Form(...),
    event_date: str = Form(...),
    description: str = Form(""),
    required_gear: str = Form(""),
    shift_title: str = Form("Asosiy smena"),
    start_time: str = Form("09:00"),
    end_time: str = Form("13:00"),
    role_name: str = Form("Umumiy ko'ngilli"),
    capacity: int = Form(15),
):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/auth", err="Huquq yetarli emas.")
    with db_session() as conn:
        try:
            create_event(
                conn, user["id"], title, category, district, address, event_date,
                description, required_gear, shift_title, start_time, end_time, role_name, capacity,
            )
            return _redirect("/organizer", msg="Yangi tadbir yaratildi!")
        except BusinessError as exc:
            return _redirect("/organizer", err=str(exc))


@app.post("/organizer/events/{event_id}/cancel")
def org_cancel_event(request: Request, event_id: int):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/auth", err="Huquq yetarli emas.")
    with db_session() as conn:
        try:
            cancel_event(conn, event_id, user)
            return _redirect("/organizer", msg="Tadbir bekor qilindi va ko'ngillilar xabardor qilindi.")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/organizer", err=str(exc))


@app.post("/organizer/applications/{app_id}/review")
def org_review_application(
    request: Request,
    app_id: int,
    decision: str = Form(...),
    reason: str = Form(""),
):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/auth", err="Huquq yetarli emas.")
    with db_session() as conn:
        try:
            review_application(conn, app_id, decision, user, reason=reason)
            return _redirect("/organizer", msg="Ariza holati yangilandi!")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/organizer", err=str(exc))


@app.post("/organizer/attendance/scan")
def org_scan_qr(request: Request, qr_code: str = Form(...), action: str = Form("check_in")):
    user = _current_user(request)
    if not user or user["role"] not in ("organizer", "admin"):
        return _redirect("/auth", err="Huquq yetarli emas.")
    with db_session() as conn:
        try:
            res = scan_qr_attendance(conn, qr_code, action, user)
            return _redirect("/organizer", msg=f"Davomat qayd etildi: {res['volunteer']} (soat: {res['worked_hours']}).")
        except (BusinessError, PermissionDeniedError) as exc:
            return _redirect("/organizer", err=str(exc))


@app.post("/admin/users/{target_id}/toggle-block")
def admin_toggle_block(request: Request, target_id: int):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/organizer", err="Faqat administrator bu amalni bajara oladi.")
    with db_session() as conn:
        row = conn.execute("SELECT is_blocked FROM users WHERE id = ?", (target_id,)).fetchone()
        if row:
            conn.execute("UPDATE users SET is_blocked = ? WHERE id = ?", (0 if row["is_blocked"] else 1, target_id))
    return _redirect("/organizer", msg="Foydalanuvchi holati yangilandi.")


@app.post("/admin/users/{target_id}/approve-organizer")
def admin_approve_org(request: Request, target_id: int):
    user = _current_user(request)
    if not user or user["role"] != "admin":
        return _redirect("/organizer", err="Faqat administrator tashkilotchini tasdiqlaydi.")
    with db_session() as conn:
        conn.execute("UPDATE users SET organizer_approved = 1 WHERE id = ?", (target_id,))
    return _redirect("/organizer", msg="Tashkilotchi hisobi tasdiqlandi.")


@app.post("/api/telegram/webhook")
async def telegram_webhook(request: Request):
    """Telegram Bot API webhook va lokal simulyator uchun yagona nuqta."""
    payload = await request.json()
    with db_session() as conn:
        result = handle_telegram_update(conn, payload)
        dispatch_outbox(conn)
    return JSONResponse(result)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "hasharchi"}
