from pydantic import BaseModel, EmailStr, field_validator


class BookingCreate(BaseModel):
    customer_name: str
    customer_email: EmailStr
    customer_phone: str
    date: str  # YYYY-MM-DD
    start_time: str  # HH:MM, hora local ART

    @field_validator("customer_name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("El nombre es obligatorio")
        return v

    @field_validator("customer_phone")
    @classmethod
    def phone_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("El teléfono es obligatorio")
        return v


class ManualBookingCreate(BaseModel):
    """Turno cargado a mano por el barbero (walk-in/telefónico) — a diferencia de
    BookingCreate, el email es opcional porque no siempre se lo pide al cliente."""

    customer_name: str
    customer_email: EmailStr | None = None
    customer_phone: str | None = None
    date: str  # YYYY-MM-DD
    start_time: str  # HH:MM, hora local ART

    @field_validator("customer_email", mode="before")
    @classmethod
    def blank_email_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None

    @field_validator("customer_name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("El nombre es obligatorio")
        return v

    @field_validator("customer_phone")
    @classmethod
    def blank_phone_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None
