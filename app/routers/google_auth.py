import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app import google_calendar, models
from app.deps import get_current_barber, get_db
from app.time_utils import now_local

router = APIRouter(prefix="/admin/calendario")

STATE_COOKIE_NAME = "google_oauth_state"


@router.get("/conectar")
def connect(barber: models.Barber = Depends(get_current_barber)):
    if not google_calendar.is_configured():
        raise HTTPException(status_code=503, detail="Google Calendar no está configurado todavía.")

    flow = google_calendar.build_flow()
    state = secrets.token_urlsafe(24)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )
    response = RedirectResponse(url=auth_url)
    response.set_cookie(STATE_COOKIE_NAME, state, max_age=600, httponly=True, samesite="lax")
    return response


@router.get("/callback")
def callback(
    request: Request,
    code: str,
    state: str,
    db: Session = Depends(get_db),
    barber: models.Barber = Depends(get_current_barber),
):
    expected_state = request.cookies.get(STATE_COOKIE_NAME)
    if not expected_state or state != expected_state:
        raise HTTPException(status_code=400, detail="Estado inválido, intentá conectar de nuevo.")

    flow = google_calendar.build_flow(state=state)
    flow.fetch_token(code=code)
    refresh_token = flow.credentials.refresh_token

    if refresh_token:
        barber.google_refresh_token = refresh_token
        barber.google_calendar_connected_at = now_local()
        db.commit()

    response = RedirectResponse(url="/admin/disponibilidad", status_code=303)
    response.delete_cookie(STATE_COOKIE_NAME)
    return response


@router.post("/desconectar")
def disconnect(db: Session = Depends(get_db), barber: models.Barber = Depends(get_current_barber)):
    if barber.google_refresh_token:
        google_calendar.revoke(barber.google_refresh_token)
        barber.google_refresh_token = None
        barber.google_calendar_connected_at = None
        db.commit()
    return RedirectResponse(url="/admin/disponibilidad", status_code=303)
