from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.config import settings

TZ = ZoneInfo(settings.timezone)
UTC = ZoneInfo("UTC")


def now_local() -> datetime:
    return datetime.now(TZ)


def parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def local_to_utc(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=TZ).astimezone(UTC)


def utc_to_local(dt: datetime) -> datetime:
    return dt.astimezone(TZ)


def format_local(dt: datetime, fmt: str = "%d/%m/%Y %H:%M") -> str:
    return utc_to_local(dt).strftime(fmt)


_WEEKDAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def format_when(dt: datetime) -> str:
    """Ej: 'Lunes 10/08/2026 09:30 hs', siempre en hora ART sin depender del locale del sistema."""
    local = utc_to_local(dt)
    weekday_name = _WEEKDAYS_ES[local.weekday()].capitalize()
    return f"{weekday_name} {local.strftime('%d/%m/%Y')} {local.strftime('%H:%M')} hs"
