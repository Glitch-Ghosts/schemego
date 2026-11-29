from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables / .env. No secrets in code."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # required (no defaults -> app refuses to start without them)
    jwt_secret: str
    admin_api_key: str

    app_name: str = "SchemeGo"
    database_url: str = "sqlite:///./schemego.db"
    jwt_expire_minutes: int = 60 * 24
    dev_mode: bool = True
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    default_country: str = "India"
    captcha_enabled: bool = True

    tavily_api_key: str = ""
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    discovery_cache_hours: int = 24
    enable_scheduler: bool = True
    monitor_interval_hours: int = 6

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "SchemeGo <no-reply@schemego.app>"

    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_claim_email: str = "mailto:admin@example.com"


settings = Settings()
