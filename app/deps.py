from typing import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app import models, security
from app.database import SessionLocal


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class RequireLoginRedirect(Exception):
    """Señala que hay que redirigir a /admin/login (sin sesión válida)."""


def get_current_barber(request: Request, db: Session = Depends(get_db)) -> models.Barber:
    token = request.cookies.get(security.SESSION_COOKIE_NAME)
    barber_id = security.read_session_token(token) if token else None
    if barber_id is None:
        raise RequireLoginRedirect()

    barber = db.get(models.Barber, barber_id)
    if barber is None:
        raise RequireLoginRedirect()

    return barber
