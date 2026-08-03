import logging
from pathlib import Path

import resend
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import settings

resend.api_key = settings.resend_api_key

_template_dir = Path(__file__).parent / "templates" / "emails"
_env = Environment(loader=FileSystemLoader(str(_template_dir)), autoescape=select_autoescape(["html"]))

logger = logging.getLogger(__name__)


def _render(template_name: str, **context) -> str:
    return _env.get_template(template_name).render(**context)


def _send(to: str, subject: str, html: str) -> None:
    if not settings.resend_api_key:
        logger.warning("RESEND_API_KEY no configurada; email no enviado (asunto=%r, destinatario=%r)", subject, to)
        return
    try:
        resend.Emails.send({"from": settings.email_from, "to": [to], "subject": subject, "html": html})
    except Exception:
        # Un problema al enviar el email no debe romper la reserva/cancelación:
        # la base de datos ya es la fuente de verdad, el email es un aviso best-effort.
        logger.exception("Falló el envío de email (asunto=%r, destinatario=%r)", subject, to)


def send_customer_confirmation(
    *, to: str, customer_name: str, barber_name: str, when_label: str, cancel_url: str
) -> None:
    html = _render(
        "confirmation_customer.html",
        customer_name=customer_name,
        barber_name=barber_name,
        when_label=when_label,
        cancel_url=cancel_url,
    )
    _send(to, "Confirmamos tu turno", html)


def send_barber_new_booking(*, to: str, customer_name: str, customer_phone: str | None, when_label: str) -> None:
    html = _render(
        "new_booking_barber.html",
        customer_name=customer_name,
        customer_phone=customer_phone,
        when_label=when_label,
    )
    _send(to, "Nuevo turno reservado", html)


def send_barber_cancel_notice(*, to: str, customer_name: str, when_label: str) -> None:
    html = _render("cancel_notice_barber.html", customer_name=customer_name, when_label=when_label)
    _send(to, "El cliente canceló su turno", html)


def send_customer_cancel_notice(*, to: str, customer_name: str, when_label: str, booking_url: str) -> None:
    html = _render(
        "cancel_notice_customer.html",
        customer_name=customer_name,
        when_label=when_label,
        booking_url=booking_url,
    )
    _send(to, "Tu turno fue cancelado", html)


def send_reminder(*, to: str, customer_name: str, barber_name: str, when_label: str, cancel_url: str) -> None:
    html = _render(
        "reminder_customer.html",
        customer_name=customer_name,
        barber_name=barber_name,
        when_label=when_label,
        cancel_url=cancel_url,
    )
    _send(to, "Recordatorio de tu turno", html)
