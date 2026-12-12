import logging
import sqlglot
from sqlglot import exp
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("copilot.tools.sql_validator")

DIALECT_MAP = {
    "postgresql": "postgres",
    "postgres": "postgres",
    "mysql": "mysql",
    "sqlite": "sqlite",
    "duckdb": "duckdb",
}


class SQLValidator:
    """Deterministic, AST-based SQL Validator supporting read-only and HITL CRUD validation."""

    def __init__(self, dialect: str = "postgres"):
        self.dialect = DIALECT_MAP.get(dialect.lower(), "postgres")
        self.always_blocked_statements = (
            exp.Drop,
            exp.Alter,
            exp.Create,
            exp.Command,
            exp.Merge,
            exp.TruncateTable,
            exp.Set,
            exp.Use,
            exp.Copy,
            exp.LoadData,
            exp.Pragma,
            exp.Transaction,
            exp.Commit,
            exp.Rollback,
            exp.Grant,
            exp.Revoke,
            exp.Execute,
        )
        self.write_statements = (exp.Insert, exp.Update, exp.Delete)
        self.blocked_functions: Set[str] = {
            "pg_sleep",
            "pg_read_file",
            "pg_read_binary_file",
            "pg_ls_dir",
            "pg_stat_file",
            "pg_terminate_backend",
            "pg_cancel_backend",
            "pg_reload_conf",
            "lo_import",
            "lo_export",
            "dblink",
            "dblink_exec",
            "dblink_connect",
            "query_to_xml",
            "sleep",
            "benchmark",
            "load_file",
            "randomblob",
            "zeroblob",
        }

    def validate(
        self,
        sql: str,
        valid_schema: Optional[Dict[str, List[str]]] = None,
        strict_mode: bool = True,
        dialect: Optional[str] = None,
        allow_writes: bool = False,
    ) -> Dict[str, Any]:
        """
        Validates SQL through AST parsing.
        valid_schema format: {"table_name": ["col1", "col2"]}
        """
        active_dialect = DIALECT_MAP.get(dialect.lower(), self.dialect) if dialect else self.dialect
        result: Dict[str, Any] = {
            "valid": True,
            "status": "SAFE",
            "errors": [],
            "warnings": [],
            "tables_used": [],
            "columns_used": [],
            "query_type": "UNKNOWN",
            "dialect": active_dialect,
            "requires_confirmation": False,
            "missing_where": False,
            "target_table": None,
        }

        if not sql or not sql.strip():
            result["errors"].append("Empty or invalid query")
            result["valid"] = False
            result["status"] = "UNSAFE"
            return result

        # 1. Parsing & Multiple Statements
        try:
            expressions = sqlglot.parse(sql, read=active_dialect)
            if not expressions or expressions[0] is None:
                raise ValueError("Empty or invalid query")
            if len(expressions) > 1:
                result["errors"].append("Multiple statements are not allowed")
                result["valid"] = False
                result["status"] = "UNSAFE"
                return result

            ast = expressions[0]
        except Exception as e:
            result["errors"].append(f"Syntax Error: {e}")
            result["valid"] = False
            result["status"] = "UNSAFE"
            return result

        # 2. Query Type Validation
        read_roots = (exp.Select, exp.Union, exp.Subquery)
        allowed_roots = read_roots + self.write_statements if allow_writes else read_roots

        if any(isinstance(ast, b) for b in self.always_blocked_statements) or not isinstance(ast, allowed_roots):
            msg = (
                "Disallowed query type. Only SELECT, INSERT, UPDATE, or DELETE queries are allowed."
                if allow_writes
                else "Disallowed query type. Only SELECT queries are allowed."
            )
            result["errors"].append(msg)
            result["valid"] = False
            result["status"] = "UNSAFE"
            return result

        # Block nested catastrophic statements (and nested writes inside SELECTs)
        nested_blocked = self.always_blocked_statements if allow_writes else (self.always_blocked_statements + self.write_statements)
        for blocked in nested_blocked:
            found = ast.find(blocked)
            if found is not None and found is not ast:
                result["errors"].append("Disallowed nested statement.")
                result["valid"] = False
                result["status"] = "UNSAFE"
                return result

        if ast.find(exp.Into) is not None:
            result["errors"].append("SELECT ... INTO is not allowed.")
            result["valid"] = False
            result["status"] = "UNSAFE"
            return result

        for func_node in ast.find_all(exp.Func):
            fname = (func_node.name if isinstance(func_node, exp.Anonymous) else func_node.sql_name()).lower()
            if fname in self.blocked_functions:
                result["errors"].append(f"Disallowed SQL function '{fname}'.")
                result["valid"] = False
                result["status"] = "UNSAFE"
                return result

        if isinstance(ast, exp.Insert):
            result["query_type"] = "INSERT"
            result["requires_confirmation"] = True
        elif isinstance(ast, exp.Update):
            result["query_type"] = "UPDATE"
            result["requires_confirmation"] = True
            if ast.args.get("where") is None:
                result["missing_where"] = True
                result["warnings"].append("Missing WHERE clause: this UPDATE will affect ALL rows.")
        elif isinstance(ast, exp.Delete):
            result["query_type"] = "DELETE"
            result["requires_confirmation"] = True
            if ast.args.get("where") is None:
                result["missing_where"] = True
                result["warnings"].append("Missing WHERE clause: this DELETE will affect ALL rows.")
        else:
            result["query_type"] = "SELECT"

        # Collect CTE names
        cte_names: Set[str] = set()
        for cte in ast.find_all(exp.CTE):
            alias = cte.alias_or_name
            if alias:
                cte_names.add(alias.lower())

        # Collect SELECT output aliases
        select_aliases: Set[str] = set()
        for alias_node in ast.find_all(exp.Alias):
            if alias_node.alias:
                select_aliases.add(alias_node.alias.lower())

        # Extract physical tables
        tables: Set[str] = set()
        for table in ast.find_all(exp.Table):
            t_name = table.name
            if t_name and t_name.lower() not in cte_names:
                tables.add(t_name)

        if result["requires_confirmation"]:
            target_node = ast.find(exp.Table)
            if target_node and target_node.name:
                result["target_table"] = target_node.name

        columns: Set[str] = set()
        for col in ast.find_all(exp.Column):
            if col.name:
                columns.add(col.name)

        result["tables_used"] = sorted(tables)
        result["columns_used"] = sorted(columns)

        # 3. Table & Column Validation against real schema
        if valid_schema and strict_mode:
            normalized_schema: Dict[str, Set[str]] = {
                t.lower(): {c.lower() for c in cols} for t, cols in valid_schema.items()
            }

            for t in tables:
                if t.lower() not in normalized_schema:
                    result["errors"].append(f"Table '{t}' does not exist.")
                    result["valid"] = False

            alias_to_table: Dict[str, str] = {}
            for table in ast.find_all(exp.Table):
                t_name = table.name
                t_alias = table.alias_or_name
                if t_name and t_alias:
                    alias_to_table[t_alias.lower()] = t_name.lower()
                if t_name:
                    alias_to_table[t_name.lower()] = t_name.lower()

            candidate_tables = [t.lower() for t in tables if t.lower() in normalized_schema]
            all_valid_cols: Set[str] = set()
            for t_key in (candidate_tables or list(normalized_schema.keys())):
                all_valid_cols.update(normalized_schema[t_key])

            for col in ast.find_all(exp.Column):
                c_name = col.name
                if not c_name or c_name == "*":
                    continue
                c_lower = c_name.lower()

                if not col.table and c_lower in select_aliases:
                    continue

                if col.table:
                    qualifier = col.table.lower()
                    if qualifier in cte_names:
                        continue
                    resolved_table = alias_to_table.get(qualifier, qualifier)
                    if resolved_table in normalized_schema:
                        if c_lower not in normalized_schema[resolved_table] and "*" not in normalized_schema[resolved_table]:
                            result["errors"].append(f"Column '{c_name}' does not exist on table '{resolved_table}'.")
                            result["valid"] = False
                    elif not cte_names:
                        result["errors"].append(f"Unknown table/alias '{col.table}' for column '{c_name}'.")
                        result["valid"] = False
                else:
                    if c_lower not in all_valid_cols and "*" not in all_valid_cols:
                        result["errors"].append(f"Column '{c_name}' does not exist.")
                        result["valid"] = False

        # 4. Complexity & Warnings (SELECT only)
        if result["query_type"] == "SELECT":
            if not ast.args.get("limit"):
                result["warnings"].append("Missing LIMIT clause.")

            if any(isinstance(e, exp.Star) for e in ast.find_all(exp.Star)):
                for select_node in ast.find_all(exp.Select):
                    if any(isinstance(proj, exp.Star) for proj in select_node.expressions):
                        result["warnings"].append("Uses SELECT *, which may be inefficient.")
                        break

        if not result["valid"]:
            result["status"] = "UNSAFE"

        return result
