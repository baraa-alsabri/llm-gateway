from cryptography.fernet import Fernet
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_USERNAME: str
    DATABASE_PASSWORD: str
    DATABASE_HOSTNAME: str
    DATABASE_PORT: str
    DATABASE_NAME: str

    ADMIN_TOKEN: str = "admin"
    ENCRYPTION_KEY: str
    LLM_TIMEOUT_SECONDS: float = 60.0

    REDIS_HOSTNAME: str
    REDIS_PORT: str
    REDIS_DB: str = "0"
    REDIS_PASSWORD: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("ENCRYPTION_KEY")
    @classmethod
    def validate_fernet_key(cls, value: str) -> str:
        try:
            Fernet(value.encode())
        except Exception as exc:
            raise ValueError("ENCRYPTION_KEY is not a valid Fernet key") from exc
        return value


settings = Settings()
