from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    resend_api_key: str = ""
    email_from: str = "onboarding@resend.dev"
    session_secret: str
    base_url: str = "http://localhost:8000"

    instagram_url: str = "https://www.instagram.com/odissea_barberstudio"
    contact_phone: str = "09999990"  # placeholder, reemplazar por el número real de contacto

    timezone: str = "America/Argentina/Buenos_Aires"
    min_lead_time_minutes: int = 30

    # Protege /internal/send-reminders: Vercel manda este valor como
    # "Authorization: Bearer <cron_secret>" en las invocaciones de cron.
    cron_secret: str = ""

    # Credenciales OAuth de Google Cloud Console (Google Calendar API) para que
    # cada barbero conecte su calendario personal. Vacío = la conexión queda
    # deshabilitada (el botón "Conectar" avisa que falta configurar esto).
    google_client_id: str = ""
    google_client_secret: str = ""


settings = Settings()
