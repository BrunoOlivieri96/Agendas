from datetime import date as date_
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import booking_service, email_utils, google_calendar, models
from app.availability import compute_all_slots
from app.config import settings
from app.deps import get_db
from app.schemas import BookingCreate
from app.time_utils import format_when, local_to_utc, now_local, parse_hhmm
from app.web import templates

router = APIRouter()

BOOKING_HORIZON_DAYS = 30

BARBER_ORDER = ["brandon", "juanma", "agustin"]


def _get_barber_or_404(db: Session, barber_slug: str) -> models.Barber:
    barber = db.query(models.Barber).filter(models.Barber.slug == barber_slug).first()
    if barber is None:
        raise HTTPException(status_code=404, detail="Barbero no encontrado")
    return barber


def _booking_page_context(request: Request, barber: models.Barber, *, error: str | None = None, status_code: int = 200):
    today = now_local().date()
    max_date = today + timedelta(days=BOOKING_HORIZON_DAYS)
    context = {
        "request": request,
        "barber": barber,
        "today": today.isoformat(),
        "max_date": max_date.isoformat(),
        "error": error,
        "instagram_url": settings.instagram_url,
        "contact_phone": settings.contact_phone,
    }
    return templates.TemplateResponse("booking.html", context, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def landing_page(request: Request, db: Session = Depends(get_db)):
    barbers = db.query(models.Barber).all()
    barbers.sort(key=lambda b: BARBER_ORDER.index(b.slug) if b.slug in BARBER_ORDER else len(BARBER_ORDER))
    return templates.TemplateResponse(
        "landing.html", {"request": request, "barbers": barbers, "instagram_url": settings.instagram_url}
    )


@router.get("/reservar/{barber_slug}", response_class=HTMLResponse)
def booking_page(request: Request, barber_slug: str, db: Session = Depends(get_db)):
    barber = _get_barber_or_404(db, barber_slug)
    return _booking_page_context(request, barber)


@router.get("/api/availability/{barber_slug}")
def api_availability(barber_slug: str, date: str, db: Session = Depends(get_db)):
    barber = _get_barber_or_404(db, barber_slug)
    try:
        target_date = date_.fromisoformat(date)
    except ValueError:
        return JSONResponse({"error": "Fecha inválida"}, status_code=400)

    setting = booking_service.load_settings(db, barber.id)
    slots = compute_all_slots(
        target_date=target_date,
        weekly_rules=booking_service.load_rules(db, barber.id),
        blocked_dates=booking_service.load_blocked_dates(db, barber.id),
        existing_appointments=booking_service.load_existing_appointments(db, barber.id, target_date),
        slot_duration_minutes=setting.slot_duration_minutes,
        buffer_minutes=setting.buffer_minutes,
        now=now_local(),
        min_lead_minutes=settings.min_lead_time_minutes,
    )
    return {
        "slots": [{"value": s.label, "label": s.label, "available": s.available} for s in slots]
    }


@router.post("/reservar/{barber_slug}", response_class=HTMLResponse)
def create_booking(
    request: Request,
    barber_slug: str,
    db: Session = Depends(get_db),
    customer_name: str = Form(...),
    customer_email: str = Form(...),
    customer_phone: str = Form(""),
    date: str = Form(...),
    start_time: str = Form(...),
):
    barber = _get_barber_or_404(db, barber_slug)

    try:
        booking = BookingCreate(
            customer_name=customer_name,
            customer_email=customer_email,
            customer_phone=customer_phone,
            date=date,
            start_time=start_time,
        )
        target_date = date_.fromisoformat(booking.date)
    except ValueError:
        return _booking_page_context(
            request, barber, error="Revisá los datos ingresados (nombre y email son obligatorios).", status_code=400
        )

    available, setting = booking_service.available_slots_for(db, barber.id, target_date)
    slot_start = local_to_utc(target_date, parse_hhmm(booking.start_time))
    slot_end = slot_start + timedelta(minutes=setting.slot_duration_minutes)

    if not any(s.start_time == slot_start for s in available):
        return _booking_page_context(request, barber, error="Ese horario ya no está disponible. Elegí otro.", status_code=409)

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
        return _booking_page_context(request, barber, error="Ese horario se acaba de ocupar. Elegí otro.", status_code=409)
    db.refresh(appointment)

    google_event_id = google_calendar.create_event(barber, appointment)
    if google_event_id:
        appointment.google_event_id = google_event_id
        db.commit()

    when_label = format_when(appointment.start_time)
    cancel_url = f"{settings.base_url}/cancelar/{appointment.cancellation_token}"

    email_utils.send_customer_confirmation(
        to=appointment.customer_email,
        customer_name=appointment.customer_name,
        barber_name=barber.name,
        when_label=when_label,
        cancel_url=cancel_url,
    )
    email_utils.send_barber_new_booking(
        to=barber.email,
        customer_name=appointment.customer_name,
        customer_phone=appointment.customer_phone,
        when_label=when_label,
    )

    return templates.TemplateResponse(
        "booking_success.html",
        {"request": request, "barber": barber, "when_label": when_label, "customer_email": appointment.customer_email},
    )


def _cancel_context(request: Request, appointment: models.Appointment | None, *, just_cancelled: bool = False):
    return {
        "request": request,
        "appointment": appointment,
        "now": now_local(),
        "when_label": format_when(appointment.start_time) if appointment else None,
        "just_cancelled": just_cancelled,
    }


@router.get("/cancelar/{token}", response_class=HTMLResponse)
def cancel_page(request: Request, token: str, db: Session = Depends(get_db)):
    appointment = db.query(models.Appointment).filter(models.Appointment.cancellation_token == token).first()
    return templates.TemplateResponse("cancel.html", _cancel_context(request, appointment))


@router.post("/cancelar/{token}", response_class=HTMLResponse)
def cancel_confirm(request: Request, token: str, db: Session = Depends(get_db)):
    appointment = db.query(models.Appointment).filter(models.Appointment.cancellation_token == token).first()

    if appointment is None or appointment.status != models.AppointmentStatus.CONFIRMED:
        return templates.TemplateResponse("cancel.html", _cancel_context(request, appointment))

    appointment.status = models.AppointmentStatus.CANCELLED
    appointment.cancelled_by = models.CancelledBy.CUSTOMER
    appointment.cancelled_at = now_local()
    db.commit()

    if appointment.google_event_id:
        google_calendar.delete_event(appointment.barber, appointment.google_event_id)

    email_utils.send_barber_cancel_notice(
        to=appointment.barber.email,
        customer_name=appointment.customer_name,
        when_label=format_when(appointment.start_time),
    )

    return templates.TemplateResponse("cancel.html", _cancel_context(request, appointment, just_cancelled=True))
