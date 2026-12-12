from typing import Optional
from sqlalchemy.ext.asyncio import AsyncEngine
from app.connectors.base import BaseConnector
from app.connectors.duckdb_connector import DuckDBConnector
from app.connectors.mongo_connector import MongoConnector
from app.connectors.sql_connector import SQLAlchemyConnector
from app.tools.postgres import get_dialect_from_url


def create_connector(
    connection_url: str, fixed_engine: Optional[AsyncEngine] = None
) -> BaseConnector:
    dialect = get_dialect_from_url(connection_url)
    if dialect == "mongodb":
        return MongoConnector(connection_url)
    if dialect == "duckdb":
        return DuckDBConnector(connection_url)
    return SQLAlchemyConnector(connection_url, fixed_engine=fixed_engine)
