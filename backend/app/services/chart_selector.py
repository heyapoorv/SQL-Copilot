from typing import List, Dict, Any, Optional
import decimal

class ChartSelectorService:
    """Deterministically selects the best chart type based on query results."""
    
    def __init__(self):
        self.time_keywords = {"date", "month", "year", "day", "timestamp", "quarter", "week", "created_at", "updated_at"}

    def determine_chart(self, columns: List[str], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not rows or not columns:
            return {"type": "table"}

        # Single Aggregate Value (KPI)
        if len(columns) == 1 and len(rows) == 1:
            val = rows[0].get(columns[0])
            if isinstance(val, (int, float, decimal.Decimal)):
                return {"type": "kpi_card", "metric": columns[0], "value": val}

        # We need at least 2 columns for a 2D chart
        if len(columns) < 2:
            return {"type": "table"}

        # Attempt to find X and Y axes
        x_axis = None
        y_axis = None
        
        # Heuristic 1: Find a time-based or categorical column for X
        for col in columns:
            if any(kw in col.lower() for kw in self.time_keywords):
                x_axis = col
                break
        
        # If no explicit time column, pick the first string/category column
        if not x_axis:
            for col in columns:
                if len(rows) > 0 and isinstance(rows[0].get(col), str):
                    x_axis = col
                    break
                    
        # If still no X, just pick the first column
        if not x_axis:
            x_axis = columns[0]

        # Heuristic 2: Find a numeric column for Y
        for col in columns:
            if col != x_axis:
                if len(rows) > 0 and isinstance(rows[0].get(col), (int, float, decimal.Decimal)):
                    y_axis = col
                    break
        
        # If no numeric Y found, default to table
        if not y_axis:
            return {"type": "table"}

        # Determine Specific Chart Type
        chart_type = "bar" # Default fallback
        
        # If X is time-based, use line chart
        if any(kw in x_axis.lower() for kw in self.time_keywords):
            chart_type = "line"
        # If X has very few unique categories, maybe pie
        else:
            unique_x = len(set(str(r.get(x_axis)) for r in rows))
            if 0 < unique_x <= 5:
                chart_type = "pie"
                
        return {
            "type": chart_type,
            "x_axis": x_axis,
            "y_axis": y_axis
        }
