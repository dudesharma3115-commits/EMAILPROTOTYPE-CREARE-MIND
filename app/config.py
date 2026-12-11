import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_path: str
    max_template_bytes: int


def load_settings() -> Settings:
    """Read configuration from environment variables. No secrets are required."""
    return Settings(
        database_path=os.getenv("EMAIL_SERVICE_DB", "emails.db"),
        max_template_bytes=int(os.getenv("EMAIL_SERVICE_MAX_TEMPLATE_BYTES", "100000")),
    )
