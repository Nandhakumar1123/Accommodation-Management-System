from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Accommodation Management API"
    api_prefix: str = "/api"
    database_url: SecretStr | None = None
    jwt_secret_key: SecretStr | None = None
    jwt_access_token_expire_minutes: int = Field(default=30, gt=0, le=1440)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )


settings = Settings()


class DatabaseConfigurationError(RuntimeError):
    """Raised when database configuration is missing or incomplete."""


def get_database_url() -> str:
    if settings.database_url is None or not settings.database_url.get_secret_value():
        raise DatabaseConfigurationError("DATABASE_URL is not configured")
    return settings.database_url.get_secret_value()