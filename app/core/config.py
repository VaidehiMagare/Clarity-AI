
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


# Resolve the project root independently of the terminal directory.
BASE_DIR = Path(__file__).resolve().parents[2]


class DatabaseSettings(BaseSettings):
    """Common database configuration."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    postgres_db: str
    db_host: str = "127.0.0.1"
    db_port: int = 5433


class AdminSettings(DatabaseSettings):
    """Credentials used for database administration and migrations."""

    postgres_user: str
    postgres_password: SecretStr

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )


class AppSettings(DatabaseSettings):
    """Restricted credentials used by the FastAPI application."""

    app_db_user: Literal["ragapp"]
    app_db_password: SecretStr

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.app_db_user,
            password=self.app_db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )
