from typing import Any, Dict


class ResponseFormatterService:
    """Formats the final API response object for the frontend."""

    @staticmethod
    def format_response(state: Dict[str, Any]) -> Dict[str, Any]:
        exec_res = state.get("execution_result") or {"columns": [], "rows": [], "metadata": {}}
        metadata = state.get("metadata") or {}
        validation = metadata.get("validation_details")
        error = state.get("error")
        success = not bool(error)

        return {
            "success": success,
            "assistant_message": state.get("assistant_message") or "",
            "sql": state.get("generated_sql") or "",
            "columns": exec_res.get("columns", []),
            "data": exec_res.get("rows", []),
            "visualization": state.get("visualization") or {"type": "table"},
            "validation": validation,
            "insights": state.get("insights"),
            "pending_action": state.get("pending_action"),
            "metadata": {
                "execution_time_seconds": exec_res.get("metadata", {}).get("execution_time_seconds", 0.0),
                "total_processing_time": state.get("execution_time", 0.0),
                "row_count": exec_res.get("metadata", {}).get("row_count", 0),
                "truncated": exec_res.get("metadata", {}).get("truncated", False),
                "intent": state.get("intent", ""),
                "dialect": state.get("dialect", "postgresql"),
                "tables_used": (validation or {}).get("tables_used") or metadata.get("tables_used", []),
                "repair_attempts": state.get("repair_attempt", 0),
                "token_usage": state.get("token_usage") or {"input_tokens": 0, "output_tokens": 0},
                "error": error,
            },
        }
