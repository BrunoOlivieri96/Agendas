"""Endpoints internos, no pensados para el navegador — hoy solo el disparador
del cron de recordatorios. Protegido por CRON_SECRET, no por sesión de barbero."""

from datetime import timedelta

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy.orm import Session

from app import email_utils, models
from app.config import settings
from app.database import SessionLocal
from app.time_utils import format_when, now_local

router = APIRouter(prefix="/internal")

# Ventana ancha (20-28hs) para no depender de en qué minuto exacto de la hora
# dispare el cron (en el plan Hobby de Vercel puede variar dentro de la hora).
REMINDER_WINDOW_MIN_HOURS = 20
REMINDER_WINDOW_MAX_HOURS = 28


def _check_cron_secret(authorization: str | None) -> None:
    expected = f"Bearer {settings.cron_secret}"
    if not settings.cron_secret or authorization != expected:
        raise HTTPException(status_code=401, detail="No autorizado")


@router.get("/send-reminders")
def send_reminders(authorization: str | None = Header(default=None)):
    _check_cron_secret(authorization)

    db: Session = SessionLocal()
    try:
        now = now_local()
        window_start = now + timedelta(hours=REMINDER_WINDOW_MIN_HOURS)
        window_end = now + timedelta(hours=REMINDER_WINDOW_MAX_HOURS)

        appointments = (
            db.query(models.Appointment)
            .filter(
                models.Appointment.status == models.AppointmentStatus.CONFIRMED,
                models.Appointment.reminder_sent_at.is_(None),
                models.Appointment.customer_email.isnot(None),
                models.Appointment.start_time >= window_start,
                models.Appointment.start_time <= window_end,
            )
            .all()
        )

        sent = 0
        for appointment in appointments:
            cancel_url = f"{settings.base_url}/cancelar/{appointment.cancellation_token}"
            email_utils.send_reminder(
                to=appointment.customer_email,
                customer_name=appointment.customer_name,
                barber_name=appointment.barber.name,
                when_label=format_when(appointment.start_time),
                cancel_url=cancel_url,
            )
            appointment.reminder_sent_at = now
            sent += 1

        db.commit()
        return {"sent": sent}
    finally:
        db.close()
