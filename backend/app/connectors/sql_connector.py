import asyncio
import logging
import time
from typing import Any, Dict, List, Optional
import sqlglot
from sqlglot import exp
from sqlalchemy import MetaData, inspect as sa_inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.connectors.base import BaseConnector
from app.core.security import sanitize_connection_error
from app.tools.postgres import build_async_engine, get_dialect_from_url
from app.tools.result_formatter import ResultFormatter, _serialize_value
from app.tools.sql_validator import DIALECT_MAP, SQLValidator

logger = logging.getLogger("copilot.connectors.sql")

_EXCLUDED_PG_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}
_TEXT_TYPE_TOKENS = ("char", "text", "string", "enum", "citext", "varchar")


class SQLAlchemyConnector(BaseConnector):
    """Connector for PostgreSQL, MySQL, and SQLite via SQLAlchemy Async."""

    def __init__(self, connection_url: str, fixed_engine: Optional[AsyncEngine] = None):
        self.connection_url = connection_url
        self.dialect = get_dialect_from_url(connection_url)
        self._owns_engine = fixed_engine is None
        self.engine = fixed_engine or build_async_engine(connection_url)
        self.session_maker = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)
        self.validator = SQLValidator(dialect=self.dialect)
        self.formatter = ResultFormatter()

    async def dispose(self) -> None:
        if self._owns_engine:
            await self.engine.dispose()

    async def test_connection(self) -> Dict[str, Any]:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return {"ok": True, "dialect": self.dialect}
        except Exception as exc:
            return {"ok": False, "error": sanitize_connection_error(exc)}

    async def _sample_column_values(
        self, conn, quoted_target: str, quoted_col: str, limit: int = 5
    ) -> List[Any]:
        try:
            res = await asyncio.wait_for(
                conn.execute(
                    text(
                        f"SELECT DISTINCT {quoted_col} FROM {quoted_target} "
                        f"WHERE {quoted_col} IS NOT NULL LIMIT :lim"
                    ),
                    {"lim": limit},
                ),
                timeout=2.0,
            )
            vals = []
            for row in res.fetchall():
                v = row[0]
                if v is not None:
                    s = str(v)
                    vals.append(s[:60] + ("..." if len(s) > 60 else ""))
            return vals
        except Exception:
            return []

    async def inspect_schema(
        self,
        schema: Optional[str] = None,
        include_samples: bool = True,
    ) -> Dict[str, Any]:
        dialect_name = self.engine.dialect.name
        preparer = self.engine.dialect.identifier_preparer

        schemas_to_reflect: List[Optional[str]] = []
        if schema is not None:
            schemas_to_reflect = [schema]
        elif dialect_name == "postgresql":
            async with self.engine.connect() as conn:
                all_schemas = await conn.run_sync(lambda sc: sa_inspect(sc).get_schema_names())
            schemas_to_reflect = [
                s
                for s in all_schemas
                if s not in _EXCLUDED_PG_SCHEMAS and not s.startswith("pg_temp")
            ][:10]
            if not schemas_to_reflect:
                schemas_to_reflect = ["public"]
        else:
            schemas_to_reflect = [None]

        tables_metadata: Dict[str, Any] = {}
        async with self.engine.begin() as conn:
            try:
                if dialect_name == "postgresql":
                    await conn.execute(text("SET TRANSACTION READ ONLY;"))
                elif dialect_name == "mysql":
                    await conn.execute(text("SET TRANSACTION READ ONLY;"))
                elif dialect_name == "sqlite":
                    await conn.execute(text("PRAGMA query_only = ON;"))

                for target_schema in schemas_to_reflect:
                    meta = MetaData(schema=target_schema)
                    await conn.run_sync(meta.reflect)

                    for table in meta.sorted_tables:
                        if table.name == "alembic_version":
                            continue

                        key_name = (
                            table.name
                            if not target_schema or target_schema == "public"
                            else f"{target_schema}.{table.name}"
                        )
                        quoted_table = preparer.quote(table.name)
                        quoted_target = (
                            f"{preparer.quote_schema(target_schema)}.{quoted_table}"
                            if target_schema and target_schema not in ("default", "public")
                            else quoted_table
                        )

                        columns = []
                        for c in table.columns:
                            col_type_str = str(c.type)
                            col_entry: Dict[str, Any] = {"name": c.name, "type": col_type_str}
                            if include_samples and any(tok in col_type_str.lower() for tok in _TEXT_TYPE_TOKENS):
                                samples = await self._sample_column_values(
                                    conn, quoted_target, preparer.quote(c.name)
                                )
                                if samples:
                                    col_entry["samples"] = samples
                            columns.append(col_entry)

                        pks = [c.name for c in table.primary_key.columns]
                        fks = [{"column": fk.parent.name, "target": fk.target_fullname} for fk in table.foreign_keys]

                        tables_metadata[key_name] = {
                            "name": key_name,
                            "raw_name": table.name,
                            "schema": target_schema or "default",
                            "columns": columns,
                            "primary_keys": pks,
                            "foreign_keys": fks,
                        }
            finally:
                if dialect_name == "sqlite":
                    try:
                        await conn.execute(text("PRAGMA query_only = OFF;"))
                    except Exception:
                        pass

        return tables_metadata

    def validate(
        self,
        query: str,
        valid_schema: Optional[Dict[str, List[str]]] = None,
        strict_mode: bool = True,
        allow_writes: bool = False,
    ) -> Dict[str, Any]:
        return self.validator.validate(
            query,
            valid_schema=valid_schema,
            strict_mode=strict_mode,
            dialect=self.dialect,
            allow_writes=allow_writes,
        )

    async def execute(
        self,
        query: str,
        timeout: int = 15,
        max_rows: int = 100,
    ) -> Dict[str, Any]:
        start_time = time.time()
        async with self.session_maker() as session:
            try:
                async with session.begin():
                    if self.dialect == "postgresql":
                        await session.execute(text("SET TRANSACTION READ ONLY;"))
                        await session.execute(text(f"SET LOCAL statement_timeout = {int(timeout * 1000)};"))
                    elif self.dialect == "mysql":
                        await session.execute(text("SET TRANSACTION READ ONLY;"))
                    elif self.dialect == "sqlite":
                        await session.execute(text("PRAGMA query_only = ON;"))

                    result = await asyncio.wait_for(session.execute(text(query)), timeout=timeout)
                    keys = list(result.keys())
                    rows = result.fetchmany(max_rows)
                    duration = time.time() - start_time
                    return self.formatter.format(keys, rows, duration, max_rows)
            except asyncio.TimeoutError:
                raise RuntimeError(f"Query timed out after {timeout}s.")
            except ValueError:
                raise
            except Exception as exc:
                logger.exception("Database execution failed.")
                raise RuntimeError(f"Database error: {sanitize_connection_error(exc)}")
            finally:
                if self.dialect == "sqlite":
                    try:
                        await session.execute(text("PRAGMA query_only = OFF;"))
                    except Exception:
                        pass

    def _quote_target(self, table_name: str) -> str:
        preparer = self.engine.dialect.identifier_preparer
        if "." in table_name:
            sch, tbl = table_name.split(".", 1)
            return f"{preparer.quote_schema(sch)}.{preparer.quote(tbl)}"
        return preparer.quote(table_name)

    def _parse_write_ast(self, query: str) -> Dict[str, Any]:
        sg_dialect = DIALECT_MAP.get(self.dialect.lower(), "postgres")
        ast = sqlglot.parse_one(query, read=sg_dialect)
        table_node = ast.find(exp.Table)
        target_table = table_node.name if table_node else ""
        if table_node and table_node.db:
            target_table = f"{table_node.db}.{table_node.name}"

        where_node = ast.args.get("where") if isinstance(ast, (exp.Update, exp.Delete)) else None
        where_sql = where_node.sql(dialect=sg_dialect) if isinstance(where_node, exp.Where) else None
        if isinstance(ast, exp.Insert):
            op_type = "INSERT"
        elif isinstance(ast, exp.Update):
            op_type = "UPDATE"
        elif isinstance(ast, exp.Delete):
            op_type = "DELETE"
        else:
            raise ValueError("Only INSERT, UPDATE, and DELETE write operations are supported.")

        return {
            "operation_type": op_type,
            "target_table": target_table,
            "where_sql": where_sql,
            "missing_where": op_type in ("UPDATE", "DELETE") and where_sql is None,
        }

    async def preview_write(self, query: str, timeout: int = 15) -> Dict[str, Any]:
        info = self._parse_write_ast(query)
        estimated_rows: Optional[int] = 1 if info["operation_type"] == "INSERT" else None

        if info["operation_type"] in ("UPDATE", "DELETE") and info["target_table"]:
            quoted = self._quote_target(info["target_table"])
            where_clause = f" {info['where_sql']}" if info["where_sql"] else ""
            count_sql = f"SELECT COUNT(*) FROM {quoted}{where_clause}"
            try:
                res = await self.execute(count_sql, timeout=min(timeout, 5), max_rows=1)
                if res["rows"]:
                    first_val = next(iter(res["rows"][0].values()))
                    estimated_rows = int(first_val)
            except Exception as exc:
                logger.debug(f"Write row estimation skipped: {exc}")

        return {
            "estimated_rows": estimated_rows,
            "target_table": info["target_table"],
            "operation_type": info["operation_type"],
            "missing_where": info["missing_where"],
        }

    async def execute_write(
        self,
        query: str,
        timeout: int = 15,
        capture_backup: bool = True,
    ) -> Dict[str, Any]:
        check = self.validate(query, valid_schema=None, strict_mode=False, allow_writes=True)
        if not check["valid"]:
            raise ValueError("; ".join(check["errors"]) or "Unsafe write query rejected.")

        info = self._parse_write_ast(query)
        target_table = info["target_table"]
        op_type = info["operation_type"]

        schema_meta = await self.inspect_schema(include_samples=False)
        table_meta = schema_meta.get(target_table) or schema_meta.get(target_table.split(".")[-1], {})
        primary_keys = list(table_meta.get("primary_keys") or [])
        if not primary_keys:
            col_names = [c["name"] for c in table_meta.get("columns", [])]
            if "id" in col_names:
                primary_keys = ["id"]

        start_time = time.time()
        backup_rows: List[Dict[str, Any]] = []
        quoted_target = self._quote_target(target_table)

        async with self.session_maker() as session:
            try:
                async with session.begin():
                    if self.dialect == "postgresql":
                        await session.execute(text(f"SET LOCAL statement_timeout = {int(timeout * 1000)};"))
                    elif self.dialect == "sqlite":
                        await session.execute(text("PRAGMA query_only = OFF;"))

                    if capture_backup and op_type in ("UPDATE", "DELETE") and target_table:
                        where_clause = f" {info['where_sql']}" if info["where_sql"] else ""
                        bkp_res = await asyncio.wait_for(
                            session.execute(text(f"SELECT * FROM {quoted_target}{where_clause} LIMIT 500")),
                            timeout=min(timeout, 5),
                        )
                        bkp_keys = list(bkp_res.keys())
                        backup_rows = [
                            {k: _serialize_value(v) for k, v in zip(bkp_keys, r)}
                            for r in bkp_res.fetchall()
                        ]

                    write_res = await asyncio.wait_for(session.execute(text(query)), timeout=timeout)
                    affected = write_res.rowcount if write_res.rowcount is not None and write_res.rowcount >= 0 else 0

                    if op_type == "INSERT" and primary_keys == ["id"]:
                        last_id = getattr(write_res, "lastrowid", None)
                        if last_id is not None and affected == 1:
                            backup_rows = [{"id": last_id}]
            except asyncio.TimeoutError:
                raise RuntimeError(f"Write query timed out after {timeout}s.")
            except Exception as exc:
                logger.exception("Write query failed and was rolled back.")
                raise RuntimeError(f"Database write error (rolled back): {sanitize_connection_error(exc)}")

        return {
            "affected_rows": affected,
            "operation_type": op_type,
            "target_table": target_table,
            "primary_keys": primary_keys,
            "backup_rows": backup_rows,
            "execution_time_seconds": round(time.time() - start_time, 4),
        }

    async def rollback_write(
        self,
        operation_type: str,
        target_table: str,
        backup_rows: List[Dict[str, Any]],
        primary_keys: List[str],
        timeout: int = 15,
    ) -> Dict[str, Any]:
        if not backup_rows or not target_table:
            raise ValueError("No backup snapshot is available to roll back this operation.")

        preparer = self.engine.dialect.identifier_preparer
        quoted_target = self._quote_target(target_table)
        restored = 0

        async with self.session_maker() as session:
            async with session.begin():
                if self.dialect == "sqlite":
                    await session.execute(text("PRAGMA query_only = OFF;"))

                if operation_type == "DELETE":
                    for row in backup_rows:
                        cols = list(row.keys())
                        col_sql = ", ".join(preparer.quote(c) for c in cols)
                        bind_sql = ", ".join(f":v_{i}" for i in range(len(cols)))
                        params = {f"v_{i}": row[c] for i, c in enumerate(cols)}
                        await session.execute(
                            text(f"INSERT INTO {quoted_target} ({col_sql}) VALUES ({bind_sql})"),
                            params,
                        )
                        restored += 1
                elif operation_type == "UPDATE":
                    if not primary_keys:
                        raise ValueError("Cannot roll back UPDATE without primary key columns.")
                    for row in backup_rows:
                        set_cols = [c for c in row.keys() if c not in primary_keys]
                        if not set_cols:
                            continue
                        set_sql = ", ".join(f"{preparer.quote(c)} = :s_{i}" for i, c in enumerate(set_cols))
                        where_sql = " AND ".join(f"{preparer.quote(pk)} = :w_{i}" for i, pk in enumerate(primary_keys))
                        params = {f"s_{i}": row[c] for i, c in enumerate(set_cols)}
                        params.update({f"w_{i}": row[pk] for i, pk in enumerate(primary_keys)})
                        res = await session.execute(
                            text(f"UPDATE {quoted_target} SET {set_sql} WHERE {where_sql}"),
                            params,
                        )
                        restored += res.rowcount or 0
                elif operation_type == "INSERT":
                    if not primary_keys:
                        raise ValueError("Cannot roll back INSERT without captured primary key values.")
                    for row in backup_rows:
                        where_sql = " AND ".join(f"{preparer.quote(pk)} = :w_{i}" for i, pk in enumerate(primary_keys))
                        params = {f"w_{i}": row[pk] for i, pk in enumerate(primary_keys)}
                        res = await session.execute(
                            text(f"DELETE FROM {quoted_target} WHERE {where_sql}"),
                            params,
                        )
                        restored += res.rowcount or 0
                else:
                    raise ValueError(f"Unsupported rollback operation '{operation_type}'.")

        return {"restored_rows": restored}

    async def get_sample_data(
        self,
        table_name: str,
        limit: int = 50,
        schema_name: Optional[str] = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        preparer = self.engine.dialect.identifier_preparer
        if "." in table_name and not schema_name:
            sch, tbl = table_name.split(".", 1)
        else:
            sch, tbl = schema_name, table_name

        quoted_table = preparer.quote(tbl)
        if sch and sch not in ("default", "public"):
            quoted_target = f"{preparer.quote_schema(sch)}.{quoted_table}"
        else:
            quoted_target = quoted_table

        async with self.engine.begin() as conn:
            try:
                if self.dialect == "postgresql":
                    await conn.execute(text("SET TRANSACTION READ ONLY;"))
                    await conn.execute(text(f"SET LOCAL statement_timeout = {int(timeout * 1000)};"))
                elif self.dialect == "mysql":
                    await conn.execute(text("SET TRANSACTION READ ONLY;"))
                elif self.dialect == "sqlite":
                    await conn.execute(text("PRAGMA query_only = ON;"))

                res = await asyncio.wait_for(
                    conn.execute(text(f"SELECT * FROM {quoted_target} LIMIT :limit"), {"limit": limit}),
                    timeout=timeout,
                )
                keys = list(res.keys())
                rows = res.fetchmany(limit)
            finally:
                if self.dialect == "sqlite":
                    try:
                        await conn.execute(text("PRAGMA query_only = OFF;"))
                    except Exception:
                        pass

        return self.formatter.format(keys, rows, execution_time=0.0, limit=limit)
