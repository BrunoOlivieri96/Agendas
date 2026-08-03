"""Cálculo de horarios disponibles para un día dado.

Función pura, sin dependencias de la base de datos, para que sea fácil de testear.
weekday sigue la convención de Python (date.weekday()): Lunes=0 ... Domingo=6.
"""

from dataclasses import dataclass
from datetime import date as date_, datetime, timedelta

from app.time_utils import local_to_utc, parse_hhmm, utc_to_local


@dataclass(frozen=True)
class AvailabilityRule:
    weekday: int
    start_time: str  # "HH:MM", hora local
    end_time: str  # "HH:MM", hora local
    is_active: bool = True


@dataclass(frozen=True)
class ExistingAppointment:
    start_time: datetime  # UTC, aware
    end_time: datetime  # UTC, aware


@dataclass(frozen=True)
class Slot:
    start_time: datetime  # UTC, aware
    end_time: datetime  # UTC, aware

    @property
    def label(self) -> str:
        return utc_to_local(self.start_time).strftime("%H:%M")


@dataclass(frozen=True)
class SlotStatus:
    start_time: datetime  # UTC, aware
    end_time: datetime  # UTC, aware
    available: bool

    @property
    def label(self) -> str:
        return utc_to_local(self.start_time).strftime("%H:%M")


def _generate_candidates(
    target_date: date_,
    weekly_rules: list[AvailabilityRule],
    slot_duration_minutes: int,
    buffer_minutes: int,
) -> list[tuple[datetime, datetime]]:
    weekday = target_date.weekday()
    applicable_rules = [r for r in weekly_rules if r.is_active and r.weekday == weekday]

    duration = timedelta(minutes=slot_duration_minutes)
    step = duration + timedelta(minutes=buffer_minutes)

    candidates: list[tuple[datetime, datetime]] = []
    for rule in applicable_rules:
        range_start = local_to_utc(target_date, parse_hhmm(rule.start_time))
        range_end = local_to_utc(target_date, parse_hhmm(rule.end_time))

        cursor = range_start
        while cursor + duration <= range_end:
            candidates.append((cursor, cursor + duration))
            cursor += step

    return candidates


def compute_available_slots(
    target_date: date_,
    weekly_rules: list[AvailabilityRule],
    blocked_dates: set[date_],
    existing_appointments: list[ExistingAppointment],
    slot_duration_minutes: int,
    buffer_minutes: int,
    now: datetime,
    min_lead_minutes: int = 30,
) -> list[Slot]:
    if target_date in blocked_dates:
        return []

    candidates = _generate_candidates(target_date, weekly_rules, slot_duration_minutes, buffer_minutes)
    if not candidates:
        return []

    buffer = timedelta(minutes=buffer_minutes)
    min_start = now + timedelta(minutes=min_lead_minutes)

    available: list[Slot] = []
    for start, end in candidates:
        if start < min_start:
            continue
        overlaps = any(
            start < appt.end_time + buffer and end + buffer > appt.start_time for appt in existing_appointments
        )
        if overlaps:
            continue
        available.append(Slot(start_time=start, end_time=end))

    return available


def compute_all_slots(
    target_date: date_,
    weekly_rules: list[AvailabilityRule],
    blocked_dates: set[date_],
    existing_appointments: list[ExistingAppointment],
    slot_duration_minutes: int,
    buffer_minutes: int,
    now: datetime,
    min_lead_minutes: int = 30,
) -> list[SlotStatus]:
    """Igual que compute_available_slots, pero devuelve TODOS los horarios del día
    (pasados exceptuados) marcando cada uno como disponible u ocupado, para que el
    front pueda pintarlos en verde/rojo en vez de simplemente omitir los ocupados."""
    if target_date in blocked_dates:
        return []

    candidates = _generate_candidates(target_date, weekly_rules, slot_duration_minutes, buffer_minutes)
    if not candidates:
        return []

    buffer = timedelta(minutes=buffer_minutes)
    min_start = now + timedelta(minutes=min_lead_minutes)

    result: list[SlotStatus] = []
    for start, end in candidates:
        if start < min_start:
            continue
        overlaps = any(
            start < appt.end_time + buffer and end + buffer > appt.start_time for appt in existing_appointments
        )
        result.append(SlotStatus(start_time=start, end_time=end, available=not overlaps))

    return result
