from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.deps import RequireLoginRedirect
from app.routers import admin, google_auth, internal, public

app = FastAPI(title="Turnos Barbería")

app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

app.include_router(public.router)
app.include_router(admin.router)
app.include_router(google_auth.router)
app.include_router(internal.router)


@app.exception_handler(RequireLoginRedirect)
async def handle_require_login(request: Request, exc: RequireLoginRedirect):
    return RedirectResponse(url="/admin/login", status_code=303)
