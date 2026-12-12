import asyncio
import logging
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional
import duckdb
import sqlglot
from sqlglot import exp

from app.connectors.base import BaseConnector
from app.tools.result_formatter import ResultFormatter, _serialize_value
from app.tools.sql_validator import SQLValidator

logger = logging.getLogger("copilot.connectors.duckdb")


def _parse_duckdb_path(connection_url: str) -> str:
    raw = (connection_url or "").strip()
    if raw == "duckdb:///:memory:":
        return ":memory:"
    if raw.startswith("duckdb:///"):
        return raw[len("duckdb:///") :]
    if raw.startswith("duckdb://"):
        return raw[len("duckdb://") :]
    return raw


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _quote_target(table_name: str) -> str:
    if "." in table_name:
        sch, tbl = table_name.split(".", 1)
        return f"{_quote_ident(sch)}.{_quote_ident(tbl)}"
    return _quote_ident(table_name)


def sanitize_table_name(filename: str) -> str:
    stem = Path(filename).stem.lower()
    cleaned = re.sub(r"[^a-z0-9_]+", "_", stem).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned or 'data'}"
    return cleaned[:60]


def load_uploaded_file_to_duckdb(
    file_path: Path, table_name: str, duckdb_path: Path
) -> Dict[str, Any]:
    """Ingests a CSV, Parquet, or Excel file into a persistent DuckDB database file."""
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    ext = file_path.suffix.lower()
    quoted_tbl = _quote_ident(table_name)

    conn = duckdb.connect(str(duckdb_path))
    try:
        if ext == ".csv":
            conn.execute(
                f"CREATE OR REPLACE TABLE {quoted_tbl} AS SELECT * FROM read_csv_auto(?, header=true)",
                [str(file_path)],
            )
        elif ext == ".parquet":
            conn.execute(
                f"CREATE OR REPLACE TABLE {quoted_tbl} AS SELECT * FROM read_parquet(?)",
                [str(file_path)],
            )
        elif ext in (".xlsx", ".xls"):
            import pandas as pd

            df = pd.read_excel(file_path, engine="openpyxl")
            conn.register("_uploaded_df", df)
            conn.execute(f"CREATE OR REPLACE TABLE {quoted_tbl} AS SELECT * FROM _uploaded_df")
            conn.unregister("_uploaded_df")
        else:
            raise ValueError(f"Unsupported file format '{ext}'. Supported: .csv, .xlsx, .parquet")

        row_count = conn.execute(f"SELECT COUNT(*) FROM {quoted_tbl}").fetchone()[0]
        cols = conn.execute(f"DESCRIBE {quoted_tbl}").fetchall()
        return {
            "table_name": table_name,
            "row_count": int(row_count),
            "columns": [{"name": c[0], "type": c[1]} for c in cols],
        }
    finally:
        conn.close()


class DuckDBConnector(BaseConnector):
    """Connector for DuckDB databases with read-only queries and HITL CRUD writes + rollback."""

    dialect: str = "duckdb"

    def __init__(self, connection_url: str):
        self.connection_url = connection_url
        self.db_path = _parse_duckdb_path(connection_url)
        self.validator = SQLValidator(dialect="duckdb")
        self.formatter = ResultFormatter()

    def _connect(self, read_only: bool = True):
        if self.db_path == ":memory:":
            return duckdb.connect(":memory:")
        return duckdb.connect(self.db_path, read_only=read_only)

    async def test_connection(self) -> Dict[str, Any]:
        def _test():
            conn = self._connect(read_only=True)
            try:
                conn.execute("SELECT 1").fetchone()
                return {"ok": True, "dialect": "duckdb"}
            finally:
                conn.close()

        try:
            return await asyncio.to_thread(_test)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def inspect_schema(
        self,
        schema: Optional[str] = None,
        include_samples: bool = True,
    ) -> Dict[str, Any]:
        def _inspect():
            conn = self._connect(read_only=True)
            try:
                tbl_rows = conn.execute(
                    "SELECT table_schema, table_name FROM information_schema.tables "
                    "WHERE table_schema NOT IN ('information_schema', 'pg_catalog') "
                    "ORDER BY table_schema, table_name"
                ).fetchall()
                tables_metadata: Dict[str, Any] = {}
                for tbl_schema, tbl_name in tbl_rows:
                    col_rows = conn.execute(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
                        [tbl_schema, tbl_name],
                    ).fetchall()
                    quoted_tbl = f"{_quote_ident(tbl_schema)}.{_quote_ident(tbl_name)}"
                    columns = []
                    for col_name, data_type in col_rows:
                        col_entry: Dict[str, Any] = {"name": col_name, "type": data_type}
                        if include_samples and ("char" in data_type.lower() or "varchar" in data_type.lower()):
                            try:
                                s_rows = conn.execute(
                                    f"SELECT DISTINCT {_quote_ident(col_name)} FROM {quoted_tbl} "
                                    f"WHERE {_quote_ident(col_name)} IS NOT NULL LIMIT 5"
                                ).fetchall()
                                samples = [str(r[0])[:60] for r in s_rows if r[0] is not None]
                                if samples:
                                    col_entry["samples"] = samples
                            except Exception:
                                pass
                        columns.append(col_entry)

                    key_name = tbl_name if tbl_schema == "main" else f"{tbl_schema}.{tbl_name}"
                    tables_metadata[key_name] = {
                        "name": key_name,
                        "raw_name": tbl_name,
                        "schema": tbl_schema,
                        "columns": columns,
                        "primary_keys": [],
                        "foreign_keys": [],
                    }
                return tables_metadata
            finally:
                conn.close()

        return await asyncio.to_thread(_inspect)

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
            dialect="duckdb",
            allow_writes=allow_writes,
        )

    async def execute(
        self,
        query: str,
        timeout: int = 15,
        max_rows: int = 100,
    ) -> Dict[str, Any]:
        def _exec():
            start_time = time.time()
            conn = self._connect(read_only=True)
            try:
                cursor = conn.execute(query)
                keys = [d[0] for d in (cursor.description or [])]
                rows = cursor.fetchmany(max_rows)
                duration = time.time() - start_time
                return self.formatter.format(keys, rows, duration, max_rows)
            finally:
                conn.close()

        return await asyncio.wait_for(asyncio.to_thread(_exec), timeout=timeout)

    def _parse_write_ast(self, query: str) -> Dict[str, Any]:
        ast = sqlglot.parse_one(query, read="duckdb")
        table_node = ast.find(exp.Table)
        target_table = table_node.name if table_node else ""
        if table_node and table_node.db:
            target_table = f"{table_node.db}.{table_node.name}"
        where_node = ast.args.get("where") if isinstance(ast, (exp.Update, exp.Delete)) else None
        where_sql = where_node.sql(dialect="duckdb") if isinstance(where_node, exp.Where) else None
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
            quoted = _quote_target(info["target_table"])
            where_clause = f" {info['where_sql']}" if info["where_sql"] else ""
            try:
                res = await self.execute(f"SELECT COUNT(*) AS cnt FROM {quoted}{where_clause}", timeout=min(timeout, 5), max_rows=1)
                if res["rows"]:
                    estimated_rows = int(res["rows"][0]["cnt"])
            except Exception:
                pass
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
            raise ValueError("; ".join(check["errors"]) or "Unsafe DuckDB write rejected.")

        info = self._parse_write_ast(query)
        op_type = info["operation_type"]
        target_table = info["target_table"]
        quoted_target = _quote_target(target_table)

        def _exec_write():
            start_time = time.time()
            conn = self._connect(read_only=False)
            backup_rows: List[Dict[str, Any]] = []
            try:
                conn.begin()
                if capture_backup and op_type in ("UPDATE", "DELETE") and target_table:
                    where_clause = f" {info['where_sql']}" if info["where_sql"] else ""
                    cur = conn.execute(f"SELECT * FROM {quoted_target}{where_clause} LIMIT 500")
                    keys = [d[0] for d in (cur.description or [])]
                    backup_rows = [
                        {k: _serialize_value(v) for k, v in zip(keys, r)}
                        for r in cur.fetchall()
                    ]
                before_cnt = conn.execute(f"SELECT COUNT(*) FROM {quoted_target}").fetchone()[0]
                conn.execute(query)
                after_cnt = conn.execute(f"SELECT COUNT(*) FROM {quoted_target}").fetchone()[0]
                conn.commit()
                if op_type == "UPDATE":
                    affected = len(backup_rows) if capture_backup else 0
                else:
                    affected = abs(int(after_cnt) - int(before_cnt))
                return {
                    "affected_rows": affected,
                    "operation_type": op_type,
                    "target_table": target_table,
                    "primary_keys": [],
                    "backup_rows": backup_rows,
                    "execution_time_seconds": round(time.time() - start_time, 4),
                }
            except Exception as exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise RuntimeError(f"DuckDB write failed (rolled back): {exc}") from exc
            finally:
                conn.close()

        return await asyncio.wait_for(asyncio.to_thread(_exec_write), timeout=timeout)

    async def rollback_write(
        self,
        operation_type: str,
        target_table: str,
        backup_rows: List[Dict[str, Any]],
        primary_keys: List[str],
        timeout: int = 15,
    ) -> Dict[str, Any]:
        if not backup_rows or not target_table:
            raise ValueError("No backup snapshot available for rollback.")
        if operation_type != "DELETE":
            raise ValueError("DuckDB rollback currently supports restoring deleted rows; UPDATE/INSERT requires a primary key.")

        quoted_target = _quote_target(target_table)

        def _rb():
            conn = self._connect(read_only=False)
            restored = 0
            try:
                conn.begin()
                for row in backup_rows:
                    cols = list(row.keys())
                    col_sql = ", ".join(_quote_ident(c) for c in cols)
                    q_marks = ", ".join("?" for _ in cols)
                    conn.execute(
                        f"INSERT INTO {quoted_target} ({col_sql}) VALUES ({q_marks})",
                        [row[c] for c in cols],
                    )
                    restored += 1
                conn.commit()
                return {"restored_rows": restored}
            except Exception as exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise RuntimeError(f"DuckDB rollback failed: {exc}") from exc
            finally:
                conn.close()

        return await asyncio.wait_for(asyncio.to_thread(_rb), timeout=timeout)

    async def get_sample_data(
        self,
        table_name: str,
        limit: int = 50,
        schema_name: Optional[str] = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        if "." in table_name and not schema_name:
            sch, tbl = table_name.split(".", 1)
        else:
            sch, tbl = schema_name, table_name
        target = f"{_quote_ident(sch)}.{_quote_ident(tbl)}" if sch else _quote_ident(tbl)
        return await self.execute(f"SELECT * FROM {target} LIMIT {int(limit)}", timeout=timeout, max_rows=limit)
