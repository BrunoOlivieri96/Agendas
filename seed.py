"""Crea los 3 barberos (con login propio), su configuración por defecto y una
disponibilidad semanal razonable si todavía no existen. Se puede correr varias
veces sin duplicar datos ni pisar contraseñas ya generadas."""

import secrets

from app import models, security
from app.database import SessionLocal

BARBERS = [
    {"slug": "brandon", "name": "Brandon", "email": "brandon@odissea.local"},
    {"slug": "juanma", "name": "Juanma", "email": "juanma@odissea.local"},
    {"slug": "agustin", "name": "Agustín", "email": "agustin@odissea.local"},
]


def _ensure_defaults_for(db, barber: models.Barber) -> None:
    if db.query(models.Setting).filter(models.Setting.barber_id == barber.id).first() is None:
        db.add(models.Setting(barber_id=barber.id, slot_duration_minutes=30, buffer_minutes=0))

    has_rules = (
        db.query(models.WeeklyAvailabilityRule)
        .filter(models.WeeklyAvailabilityRule.barber_id == barber.id)
        .first()
        is not None
    )
    if not has_rules:
        # Lunes(0) a Sábado(5): 9-13 y 16-20. Domingo(6): cerrado.
        for weekday in range(6):
            db.add(
                models.WeeklyAvailabilityRule(
                    barber_id=barber.id, weekday=weekday, start_time="09:00", end_time="13:00"
                )
            )
            db.add(
                models.WeeklyAvailabilityRule(
                    barber_id=barber.id, weekday=weekday, start_time="16:00", end_time="20:00"
                )
            )


def main() -> None:
    db = SessionLocal()
    try:
        print("Credenciales de acceso al panel (guardalas, no se vuelven a mostrar):\n")
        for data in BARBERS:
            barber = db.query(models.Barber).filter(models.Barber.slug == data["slug"]).first()
            if barber is None:
                temp_password = secrets.token_urlsafe(9)
                barber = models.Barber(
                    slug=data["slug"],
                    name=data["name"],
                    email=data["email"],
                    password_hash=security.hash_password(temp_password),
                )
                db.add(barber)
                db.flush()  # asigna barber.id sin cerrar la transacción
                print(f"  {data['name']}: {data['email']} / {temp_password}")
            else:
                print(f"  {data['name']}: {barber.email} (ya existía, contraseña sin cambios)")

            _ensure_defaults_for(db, barber)

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main()
