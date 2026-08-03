from datetime import date as date_
from datetime import time as time_
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import booking_service, email_utils, google_calendar, models, security
from app.config import settings
from app.deps import get_current_barber, get_db
from app.schemas import ManualBookingCreate
from app.time_utils import format_when, local_to_utc, now_local, parse_hhmm, utc_to_local
from app.web import templates

router = APIRouter(prefix="/admin")

WEEKDAY_NAMES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
BOOKING_HORIZON_DAYS = 30
MAX_BLOCK_RANGE_DAYS = 60


# ---- Login / logout ----------------------------------------------------

@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("admin_login.html", {"request": request})


@router.post("/login")
def login_submit(
    request: Request,
    db: Session = Depends(get_db),
    email: str = Form(...),
    password: str = Form(...),
):
    barber = db.query(models.Barber).filter(models.Barber.email == email.strip().lower()).first()
    if barber is None or not security.verify_password(password, barber.password_hash):
        return templates.TemplateResponse(
            "admin_login.html", {"request": request, "error": "Email o contraseña incorrectos."}, status_code=401
        )

    token = security.create_session_token(barber.id)
    response = RedirectResponse(url="/admin", status_code=303)
    response.set_cookie(
        key=security.SESSION_COOKIE_NAME,
        value=token,
        max_age=security.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=not settings.base_url.startswith("http://localhost"),
        samesite="lax",
    )
    return response


@router.post("/logout")
def logout_submit():
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie(security.SESSION_COOKIE_NAME)
    return response


# ---- Dashboard -----------------------------------------------------------

def _group_appointments_by_day(appointments: list[models.Appointment], now: object):
    grouped: list[tuple[str, list[dict]]] = []
    current_day = None
    current_list: list[dict] | None = None

    for appt in appointments:
        local_dt = utc_to_local(appt.start_time)
        local_date = local_dt.date()
        if local_date != current_day:
            current_day = local_date
            current_list = []
            day_label = f"{WEEKDAY_NAMES[local_date.weekday()]} {local_date.strftime('%d/%m/%Y')}"
            grouped.append((day_label, current_list))
        current_list.append(
            {
                "id": appt.id,
                "customer_name": appt.customer_name,
                "customer_email": appt.customer_email,
                "customer_phone": appt.customer_phone,
                "time_label": local_dt.strftime("%H:%M"),
                "is_past": appt.start_time < now,
            }
        )

    return grouped


@router.get("", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    now = now_local()
    today_start = local_to_utc(now.date(), time_(0, 0))
    appointments = (
        db.query(models.Appointment)
        .filter(
            models.Appointment.barber_id == barber.id,
            models.Appointment.status == models.AppointmentStatus.CONFIRMED,
            models.Appointment.start_time >= today_start,
        )
        .order_by(models.Appointment.start_time)
        .all()
    )
    grouped = _group_appointments_by_day(appointments, now)
    return templates.TemplateResponse(
        "admin_dashboard.html", {"request": request, "grouped": grouped, "barber": barber}
    )


@router.post("/turnos/{appointment_id}/cancelar")
def cancel_by_barber(
    appointment_id: int,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    appointment = db.get(models.Appointment, appointment_id)
    if (
        appointment is not None
        and appointment.barber_id == barber.id
        and appointment.status == models.AppointmentStatus.CONFIRMED
    ):
        appointment.status = models.AppointmentStatus.CANCELLED
        appointment.cancelled_by = models.CancelledBy.BARBER
        appointment.cancelled_at = now_local()
        db.commit()

        if appointment.google_event_id:
            google_calendar.delete_event(barber, appointment.google_event_id)

        if appointment.customer_email:
            email_utils.send_customer_cancel_notice(
                to=appointment.customer_email,
                customer_name=appointment.customer_name,
                when_label=format_when(appointment.start_time),
                booking_url=f"{settings.base_url}/reservar/{barber.slug}",
            )

    return RedirectResponse(url="/admin", status_code=303)


@router.post("/turnos/{appointment_id}/no-show")
def mark_no_show(
    appointment_id: int,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    appointment = db.get(models.Appointment, appointment_id)
    if (
        appointment is not None
        and appointment.barber_id == barber.id
        and appointment.status == models.AppointmentStatus.CONFIRMED
    ):
        appointment.status = models.AppointmentStatus.NO_SHOW
        db.commit()

    return RedirectResponse(url="/admin", status_code=303)


# ---- Carga manual de turnos ------------------------------------------------

def _new_appointment_context(request: Request, barber: models.Barber, *, error: str | None = None):
    today = now_local().date()
    max_date = today + timedelta(days=BOOKING_HORIZON_DAYS)
    return {
        "request": request,
        "barber": barber,
        "today": today.isoformat(),
        "max_date": max_date.isoformat(),
        "error": error,
    }


@router.get("/turnos/nuevo", response_class=HTMLResponse)
def new_appointment_page(
    request: Request,
    barber: models.Barber = Depends(get_current_barber),
):
    return templates.TemplateResponse("admin_new_appointment.html", _new_appointment_context(request, barber))


@router.post("/turnos/nuevo", response_class=HTMLResponse)
def new_appointment_submit(
    request: Request,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
    customer_name: str = Form(...),
    customer_email: str = Form(""),
    customer_phone: str = Form(""),
    date: str = Form(...),
    start_time: str = Form(...),
):
    try:
        booking = ManualBookingCreate(
            customer_name=customer_name,
            customer_email=customer_email or None,
            customer_phone=customer_phone,
            date=date,
            start_time=start_time,
        )
        target_date = date_.fromisoformat(booking.date)
    except ValueError:
        context = _new_appointment_context(request, barber, error="Revisá los datos ingresados (el nombre es obligatorio).")
        return templates.TemplateResponse("admin_new_appointment.html", context, status_code=400)

    available, setting = booking_service.available_slots_for(db, barber.id, target_date)
    slot_start = local_to_utc(target_date, parse_hhmm(booking.start_time))
    slot_end = slot_start + timedelta(minutes=setting.slot_duration_minutes)

    if not any(s.start_time == slot_start for s in available):
        context = _new_appointment_context(request, barber, error="Ese horario ya no está disponible. Elegí otro.")
        return templates.TemplateResponse("admin_new_appointment.html", context, status_code=409)

    appointment = models.Appointment(
        barber_id=barber.id,
        customer_name=booking.customer_name,
        customer_email=booking.customer_email,
        customer_phone=booking.customer_phone,
        start_time=slot_start,
        end_time=slot_end,
    )
    db.add(appointment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        context = _new_appointment_context(request, barber, error="Ese horario se acaba de ocupar. Elegí otro.")
        return templates.TemplateResponse("admin_new_appointment.html", context, status_code=409)
    db.refresh(appointment)

    google_event_id = google_calendar.create_event(barber, appointment)
    if google_event_id:
        appointment.google_event_id = google_event_id
        db.commit()

    if appointment.customer_email:
        when_label = format_when(appointment.start_time)
        cancel_url = f"{settings.base_url}/cancelar/{appointment.cancellation_token}"
        email_utils.send_customer_confirmation(
            to=appointment.customer_email,
            customer_name=appointment.customer_name,
            barber_name=barber.name,
            when_label=when_label,
            cancel_url=cancel_url,
        )

    return RedirectResponse(url="/admin", status_code=303)


# ---- Disponibilidad semanal ----------------------------------------------

@router.get("/disponibilidad", response_class=HTMLResponse)
def availability_page(
    request: Request,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    rules = (
        db.query(models.WeeklyAvailabilityRule)
        .filter(models.WeeklyAvailabilityRule.barber_id == barber.id)
        .order_by(models.WeeklyAvailabilityRule.weekday)
        .all()
    )
    setting = db.query(models.Setting).filter(models.Setting.barber_id == barber.id).first()
    if setting is None:
        setting = models.Setting(barber_id=barber.id, slot_duration_minutes=30, buffer_minutes=0)

    days = []
    for wd in range(7):
        day_rules = [r for r in rules if r.weekday == wd]
        days.append(
            {
                "weekday": wd,
                "name": WEEKDAY_NAMES[wd],
                "range1": day_rules[0] if len(day_rules) > 0 else None,
                "range2": day_rules[1] if len(day_rules) > 1 else None,
            }
        )

    return templates.TemplateResponse(
        "admin_availability.html",
        {
            "request": request,
            "days": days,
            "setting": setting,
            "barber": barber,
            "google_configured": google_calendar.is_configured(),
        },
    )


@router.post("/disponibilidad")
async def availability_save(
    request: Request,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    form = await request.form()

    try:
        slot_duration = max(5, int(form.get("slot_duration_minutes", "30")))
    except ValueError:
        slot_duration = 30
    try:
        buffer_minutes = max(0, int(form.get("buffer_minutes", "0")))
    except ValueError:
        buffer_minutes = 0

    new_rules = []
    for wd in range(7):
        for r in (1, 2):
            start = (form.get(f"d{wd}_r{r}_start") or "").strip()
            end = (form.get(f"d{wd}_r{r}_end") or "").strip()
            if start and end:
                new_rules.append(
                    models.WeeklyAvailabilityRule(
                        barber_id=barber.id, weekday=wd, start_time=start, end_time=end, is_active=True
                    )
                )

    db.query(models.WeeklyAvailabilityRule).filter(models.WeeklyAvailabilityRule.barber_id == barber.id).delete()
    db.add_all(new_rules)

    setting = db.query(models.Setting).filter(models.Setting.barber_id == barber.id).first()
    if setting is None:
        setting = models.Setting(barber_id=barber.id)
        db.add(setting)
    setting.slot_duration_minutes = slot_duration
    setting.buffer_minutes = buffer_minutes

    db.commit()
    return RedirectResponse(url="/admin/disponibilidad", status_code=303)


# ---- Fechas bloqueadas ----------------------------------------------------

@router.get("/bloqueos", response_class=HTMLResponse)
def blocked_dates_page(
    request: Request,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    today = now_local().date()
    rows = (
        db.query(models.BlockedDate)
        .filter(models.BlockedDate.barber_id == barber.id, models.BlockedDate.date >= today)
        .order_by(models.BlockedDate.date)
        .all()
    )
    return templates.TemplateResponse(
        "admin_blocked_dates.html", {"request": request, "blocked_dates": rows, "barber": barber}
    )


@router.post("/bloqueos")
def blocked_dates_add(
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
    date_from: str = Form(...),
    date_to: str = Form(""),
    reason: str = Form(""),
    apply_to_all: str = Form(""),
):
    try:
        start = date_.fromisoformat(date_from)
        end = date_.fromisoformat(date_to) if date_to else start
    except ValueError:
        return RedirectResponse(url="/admin/bloqueos", status_code=303)

    if end < start:
        start, end = end, start
    if (end - start).days > MAX_BLOCK_RANGE_DAYS:
        end = start + timedelta(days=MAX_BLOCK_RANGE_DAYS)

    if apply_to_all:
        target_barber_ids = [b.id for b in db.query(models.Barber.id).all()]
    else:
        target_barber_ids = [barber.id]

    reason_clean = reason.strip() or None
    current = start
    while current <= end:
        for target_id in target_barber_ids:
            exists = (
                db.query(models.BlockedDate)
                .filter(models.BlockedDate.barber_id == target_id, models.BlockedDate.date == current)
                .first()
            )
            if exists is None:
                db.add(models.BlockedDate(barber_id=target_id, date=current, reason=reason_clean))
        current += timedelta(days=1)

    db.commit()
    return RedirectResponse(url="/admin/bloqueos", status_code=303)


@router.post("/bloqueos/{blocked_id}/eliminar")
def blocked_dates_delete(
    blocked_id: int,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    row = db.get(models.BlockedDate, blocked_id)
    if row is not None and row.barber_id == barber.id:
        db.delete(row)
        db.commit()
    return RedirectResponse(url="/admin/bloqueos", status_code=303)
