from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base
from app.core.config import settings


def build_async_engine(database_url: str, echo: bool = False) -> AsyncEngine:
    kwargs = {"echo": echo}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_pre_ping"] = True
    return create_async_engine(database_url, **kwargs)


def get_dialect_from_url(database_url: str) -> str:
    lower = (database_url or "").lower()
    if lower.startswith("mongodb://") or lower.startswith("mongodb+srv://"):
        return "mongodb"
    if lower.startswith("duckdb://"):
        return "duckdb"
    if "mysql" in lower:
        return "mysql"
    if "sqlite" in lower:
        return "sqlite"
    return "postgresql"


engine = build_async_engine(settings.DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()
