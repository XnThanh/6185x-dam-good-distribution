from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables (see .env.example)."""

    database_url: str = "postgresql://dgd:dgd@localhost:5432/dgd"
    atlas_url: str = "http://localhost:8001"
    api_url: str = "http://localhost:8000"            # how mock Atlas reaches our API
    internal_api_token: str = "dev-internal-token"    # shared secret for /internal calls
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "commencement-tickets@mit.edu"
    allocation_cron: str = "0 3 * * *"
    timezone: str = "America/New_York"


settings = Settings()
