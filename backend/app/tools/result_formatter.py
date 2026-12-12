import datetime
import decimal
from typing import Any, Dict, List


def _serialize_value(val: Any) -> Any:
    if isinstance(val, decimal.Decimal):
        return float(val)
    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return val


class ResultFormatter:
    """Formats raw database result sets into normalized JSON structures."""

    @staticmethod
    def format(keys: List[str], rows: List[Any], execution_time: float, limit: int) -> Dict[str, Any]:
        formatted_rows = [
            {k: _serialize_value(v) for k, v in zip(keys, row)}
            for row in rows
        ]
        truncated = len(rows) >= limit

        return {
            "columns": keys,
            "rows": formatted_rows,
            "metadata": {
                "execution_time_seconds": round(execution_time, 4),
                "row_count": len(rows),
                "truncated": truncated,
                "limit_applied": limit,
            },
        }
