from datetime import date, datetime

from app.availability import AvailabilityRule, ExistingAppointment, compute_all_slots, compute_available_slots
from app.time_utils import TZ, local_to_utc, parse_hhmm

MONDAY = date(2026, 8, 10)
assert MONDAY.weekday() == 0  # confirma que la fecha usada en los tests es un lunes

EARLY_MORNING = datetime(2026, 8, 1, 0, 0, tzinfo=TZ)  # "ahora" muy anterior, no afecta los tests que no son de "hoy"


def test_blocked_date_returns_no_slots():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="13:00")]
    slots = compute_available_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates={MONDAY},
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert slots == []


def test_no_rule_for_weekday_returns_no_slots():
    tuesday = date(2026, 8, 11)
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="13:00")]  # solo lunes
    slots = compute_available_slots(
        target_date=tuesday,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert slots == []


def test_basic_range_generates_expected_slots():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="10:30")]
    slots = compute_available_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert [s.label for s in slots] == ["09:00", "09:30", "10:00"]


def test_split_shift_two_ranges():
    rules = [
        AvailabilityRule(weekday=0, start_time="09:00", end_time="10:00"),
        AvailabilityRule(weekday=0, start_time="16:00", end_time="17:00"),
    ]
    slots = compute_available_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert [s.label for s in slots] == ["09:00", "09:30", "16:00", "16:30"]


def test_inactive_rule_is_ignored():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="10:00", is_active=False)]
    slots = compute_available_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert slots == []


def test_existing_appointment_blocks_exact_slot():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="10:00")]
    booked_start = local_to_utc(MONDAY, parse_hhmm("09:30"))
    booked_end = local_to_utc(MONDAY, parse_hhmm("10:00"))
    slots = compute_available_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[ExistingAppointment(start_time=booked_start, end_time=booked_end)],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert [s.label for s in slots] == ["09:00"]


def test_buffer_expands_blocked_window_around_existing_appointment():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="11:00")]
    booked_start = local_to_utc(MONDAY, parse_hhmm("09:30"))
    booked_end = local_to_utc(MONDAY, parse_hhmm("10:00"))
    slots = compute_available_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[ExistingAppointment(start_time=booked_start, end_time=booked_end)],
        slot_duration_minutes=30,
        buffer_minutes=15,
        now=EARLY_MORNING,
    )
    # Con buffer de 15 min, el turno de 09:30-10:00 bloquea también 09:15-09:30 y 10:00-10:15,
    # así que 09:00 (termina 09:30) y 09:45 (empieza dentro del buffer previo) también caen.
    labels = [s.label for s in slots]
    assert "09:30" not in labels
    assert "10:00" not in labels


def test_past_slots_excluded_for_today_with_lead_time():
    today = date(2026, 8, 10)
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="12:00")]
    now = local_to_utc(today, parse_hhmm("10:00")).astimezone(TZ)
    slots = compute_available_slots(
        target_date=today,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=now,
        min_lead_minutes=30,
    )
    labels = [s.label for s in slots]
    assert "09:00" not in labels
    assert "10:00" not in labels  # dentro del margen de anticipación de 30 min
    assert "10:30" in labels


def test_all_slots_marks_booked_slot_as_unavailable():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="10:00")]
    booked_start = local_to_utc(MONDAY, parse_hhmm("09:30"))
    booked_end = local_to_utc(MONDAY, parse_hhmm("10:00"))
    slots = compute_all_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates=set(),
        existing_appointments=[ExistingAppointment(start_time=booked_start, end_time=booked_end)],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    by_label = {s.label: s.available for s in slots}
    assert by_label == {"09:00": True, "09:30": False}


def test_all_slots_blocked_date_returns_empty():
    rules = [AvailabilityRule(weekday=0, start_time="09:00", end_time="10:00")]
    slots = compute_all_slots(
        target_date=MONDAY,
        weekly_rules=rules,
        blocked_dates={MONDAY},
        existing_appointments=[],
        slot_duration_minutes=30,
        buffer_minutes=0,
        now=EARLY_MORNING,
    )
    assert slots == []
