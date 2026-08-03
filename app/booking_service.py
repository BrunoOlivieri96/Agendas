"""Carga de datos de disponibilidad/turnos desde la DB, compartida entre el
flujo de reserva pública y la carga manual de turnos por el barbero."""

from datetime import date as date_
from datetime import time as time_
from datetime import timedelta

from sqlalchemy.orm import Session

from app import models
from app.availability import AvailabilityRule, ExistingAppointment, Slot, compute_available_slots
from app.config import settings
from app.time_utils import local_to_utc, now_local


def load_rules(db: Session, barber_id: int) -> list[AvailabilityRule]:
    rows = (
        db.query(models.WeeklyAvailabilityRule)
        .filter(
            models.WeeklyAvailabilityRule.barber_id == barber_id,
            models.WeeklyAvailabilityRule.is_active.is_(True),
        )
        .all()
    )
    return [
        AvailabilityRule(weekday=r.weekday, start_time=r.start_time, end_time=r.end_time, is_active=r.is_active)
        for r in rows
    ]


def load_blocked_dates(db: Session, barber_id: int) -> set[date_]:
    rows = db.query(models.BlockedDate.date).filter(models.BlockedDate.barber_id == barber_id).all()
    return {r[0] for r in rows}


def load_settings(db: Session, barber_id: int) -> models.Setting:
    row = db.query(models.Setting).filter(models.Setting.barber_id == barber_id).first()
    if row is None:
        row = models.Setting(barber_id=barber_id, slot_duration_minutes=30, buffer_minutes=0)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def load_existing_appointments(db: Session, barber_id: int, target_date: date_) -> list[ExistingAppointment]:
    day_start = local_to_utc(target_date, time_(0, 0))
    day_end = local_to_utc(target_date + timedelta(days=1), time_(0, 0))
    rows = (
        db.query(models.Appointment)
        .filter(
            models.Appointment.barber_id == barber_id,
            models.Appointment.status == models.AppointmentStatus.CONFIRMED,
            models.Appointment.start_time >= day_start,
            models.Appointment.start_time < day_end,
        )
        .all()
    )
    return [ExistingAppointment(start_time=r.start_time, end_time=r.end_time) for r in rows]


def available_slots_for(db: Session, barber_id: int, target_date: date_) -> tuple[list[Slot], models.Setting]:
    setting = load_settings(db, barber_id)
    slots = compute_available_slots(
        target_date=target_date,
        weekly_rules=load_rules(db, barber_id),
        blocked_dates=load_blocked_dates(db, barber_id),
        existing_appointments=load_existing_appointments(db, barber_id, target_date),
        slot_duration_minutes=setting.slot_duration_minutes,
        buffer_minutes=setting.buffer_minutes,
        now=now_local(),
        min_lead_minutes=settings.min_lead_time_minutes,
    )
    return slots, setting
