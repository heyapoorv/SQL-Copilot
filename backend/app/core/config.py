from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    LOG_FORMAT: str = "auto"
    PROJECT_NAME: str = "Enterprise AI SQL Copilot"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    GEMINI_API_KEY: str = ""
    MODEL_NAME: str = "gemini-2.5-flash"
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSION: int = 1024

    PINECONE_API_KEY: Optional[str] = None
    PINECONE_INDEX: Optional[str] = None

    DATABASE_URL: str = "postgresql+asyncpg://admin:password@localhost:5432/copilot_db"
    REDIS_URL: str = "redis://localhost:6379/0"

    LANGSMITH_API_KEY: Optional[str] = None
    LANGSMITH_TRACING: bool = False

    QUERY_TIMEOUT_SECONDS: int = 15
    MAX_ROWS: int = 100
    MAX_REQUESTS_PER_MINUTE: int = 60
    MAX_CONCURRENT_REQUESTS: int = 5
    DEFAULT_DIALECT: str = "postgresql"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    API_AUTH_ENABLED: bool = False
    API_AUTH_TOKEN: Optional[str] = None
    JWT_SECRET_KEY: Optional[str] = None
    JWT_ALGORITHM: str = "HS256"
    SUPER_ADMIN_EMAIL: str = "abc@gmail.com"
    CONNECTION_ENCRYPTION_KEY: Optional[str] = None
    ALLOW_PRIVATE_DB_HOSTS: bool = True
    ALLOW_SQLITE_CONNECTIONS: bool = True
    ALLOW_DEFAULT_DB_WRITES: bool = False
    UPLOAD_DIR: str = "data/uploads"
    JWT_EXPIRY_MINUTES: int = 1440

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return (self.ENVIRONMENT or "development").strip().lower() == "production"

    @property
    def cors_origins_list(self) -> List[str]:
        if not self.CORS_ORIGINS:
            return []
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def validate_production_settings(self) -> None:
        """Fail fast on insecure configuration when ENVIRONMENT=production."""
        if not self.is_production:
            return

        errors: List[str] = []
        if not self.API_AUTH_ENABLED:
            errors.append("API_AUTH_ENABLED must be true in production.")
        if not self.JWT_SECRET_KEY and not self.API_AUTH_TOKEN:
            errors.append("JWT_SECRET_KEY or API_AUTH_TOKEN must be configured in production.")
        if not self.CONNECTION_ENCRYPTION_KEY:
            errors.append("CONNECTION_ENCRYPTION_KEY must be configured in production.")
        origins = self.cors_origins_list
        if not origins or "*" in origins:
            errors.append("CORS_ORIGINS must specify explicit origins (not '*') in production.")
        if errors:
            raise RuntimeError("Invalid production security configuration: " + " ".join(errors))


settings = Settings()
