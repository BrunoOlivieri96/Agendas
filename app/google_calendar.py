"""Sincronización unidireccional web -> Google Calendar personal de cada barbero.

No lee el calendario personal del barbero (no hay chequeo de disponibilidad
contra eventos de Google): solo crea/borra el evento correspondiente cuando se
reserva/cancela un turno en la app. Cualquier error acá se loggea pero nunca
rompe la reserva/cancelación — la base de datos sigue siendo la fuente de verdad.
"""

import logging

import requests
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app import models
from app.config import settings
from app.time_utils import TZ

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"


def is_configured() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def redirect_uri() -> str:
    return f"{settings.base_url}/admin/calendario/callback"


def build_flow(state: str | None = None) -> Flow:
    client_config = {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": AUTH_URI,
            "token_uri": TOKEN_URI,
            "redirect_uris": [redirect_uri()],
        }
    }
    flow = Flow.from_client_config(client_config, scopes=SCOPES, state=state)
    flow.redirect_uri = redirect_uri()
    return flow


def build_service(barber: models.Barber):
    """Cliente de la Calendar API para este barbero, o None si no conectó su
    calendario (o falta configuración global de Google)."""
    if not is_configured() or not barber.google_refresh_token:
        return None

    creds = Credentials(
        token=None,
        refresh_token=barber.google_refresh_token,
        token_uri=TOKEN_URI,
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        scopes=SCOPES,
    )
    try:
        creds.refresh(GoogleAuthRequest())
    except Exception:
        logger.exception("No se pudo refrescar el token de Google Calendar de %s", barber.slug)
        return None

    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def create_event(barber: models.Barber, appointment: models.Appointment) -> str | None:
    service = build_service(barber)
    if service is None:
        return None

    description_lines = ["Turno reservado por la web de Odissea Barber Studio."]
    if appointment.customer_phone:
        description_lines.append(f"Teléfono: {appointment.customer_phone}")
    if appointment.customer_email:
        description_lines.append(f"Email: {appointment.customer_email}")

    event = {
        "summary": f"Turno: {appointment.customer_name}",
        "description": "\n".join(description_lines),
        "start": {"dateTime": appointment.start_time.isoformat(), "timeZone": str(TZ)},
        "end": {"dateTime": appointment.end_time.isoformat(), "timeZone": str(TZ)},
    }

    try:
        created = service.events().insert(calendarId="primary", body=event).execute()
        return created.get("id")
    except HttpError:
        logger.exception("Error creando evento en Google Calendar para %s", barber.slug)
        return None


def delete_event(barber: models.Barber, google_event_id: str) -> None:
    service = build_service(barber)
    if service is None:
        return
    try:
        service.events().delete(calendarId="primary", eventId=google_event_id).execute()
    except HttpError:
        logger.exception("Error borrando evento (%s) de Google Calendar para %s", google_event_id, barber.slug)


def revoke(refresh_token: str) -> None:
    try:
        requests.post(REVOKE_URI, params={"token": refresh_token}, timeout=10)
    except Exception:
        logger.exception("No se pudo revocar el token de Google Calendar")
