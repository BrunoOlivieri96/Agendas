import enum
import uuid
from datetime import date as date_, datetime

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Boolean,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class AppointmentStatus(str, enum.Enum):
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


class CancelledBy(str, enum.Enum):
    CUSTOMER = "CUSTOMER"
    BARBER = "BARBER"


class Barber(Base):
    """Cada barbero tiene su propio login y su propia agenda (disponibilidad,
    bloqueos, turnos). slug se usa en las URLs públicas (ej. /reservar/brandon)."""

    __tablename__ = "barbers"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Google Calendar personal del barbero (opcional). Si es NULL, el barbero no
    # conectó su calendario y la sincronización se saltea silenciosamente.
    google_refresh_token: Mapped[str | None] = mapped_column(String(512), nullable=True)
    google_calendar_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WeeklyAvailabilityRule(Base):
    """Una fila = un rango horario dentro de un día de semana, para un barbero puntual.

    weekday sigue la convención de Python (date.weekday()): Lunes=0 ... Domingo=6.
    Puede haber varias filas activas para el mismo barbero+weekday (turno partido).
    """

    __tablename__ = "weekly_availability_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    barber_id: Mapped[int] = mapped_column(ForeignKey("barbers.id", ondelete="CASCADE"), nullable=False)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)  # "HH:MM", hora local ART
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)  # "HH:MM", hora local ART
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (Index("ix_weekly_availability_rules_barber_weekday", "barber_id", "weekday"),)


class BlockedDate(Base):
    __tablename__ = "blocked_dates"

    id: Mapped[int] = mapped_column(primary_key=True)
    barber_id: Mapped[int] = mapped_column(ForeignKey("barbers.id", ondelete="CASCADE"), nullable=False)
    date: Mapped[date_] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (UniqueConstraint("barber_id", "date", name="ux_blocked_dates_barber_date"),)


class Setting(Base):
    """Configuración de turno propia de cada barbero (duración, buffer)."""

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    barber_id: Mapped[int] = mapped_column(
        ForeignKey("barbers.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    buffer_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    barber_id: Mapped[int] = mapped_column(ForeignKey("barbers.id", ondelete="CASCADE"), nullable=False)
    barber: Mapped["Barber"] = relationship()

    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Nullable: los turnos cargados a mano por el barbero (walk-ins/telefónicos)
    # no siempre tienen email. La reserva pública lo sigue exigiendo a nivel de schema.
    customer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # UTC, aware. end_time se calcula y guarda al momento de la reserva para no
    # verse afectado si luego cambia slot_duration_minutes en Setting.
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(AppointmentStatus, name="appointment_status"),
        default=AppointmentStatus.CONFIRMED,
        nullable=False,
    )
    cancelled_by: Mapped[CancelledBy | None] = mapped_column(
        Enum(CancelledBy, name="cancelled_by"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Se completa cuando se manda el recordatorio automático, para no reenviarlo.
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Id del evento creado en el Google Calendar del barbero (si tiene uno conectado),
    # para poder borrarlo si el turno se cancela.
    google_event_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Identificador separado del id, no adivinable, para el link público de cancelación.
    cancellation_token: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4())
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_appointments_barber_status_start_time", "barber_id", "status", "start_time"),
        # Resguardo a nivel DB ante condiciones de carrera: dos requests casi
        # simultáneos no pueden confirmar el mismo horario exacto con el mismo barbero.
        # Dos barberos distintos SÍ pueden tener turnos a la misma hora (son sillas independientes).
        Index(
            "ux_appointments_confirmed_barber_start_time",
            "barber_id",
            "start_time",
            unique=True,
            postgresql_where=text("status = 'CONFIRMED'"),
        ),
    )
