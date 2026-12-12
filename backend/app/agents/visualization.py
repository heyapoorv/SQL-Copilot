import logging
from typing import Any, Dict
from app.services.chart_selector import ChartSelectorService
from app.services.response_formatter import ResponseFormatterService
from app.graph.state import AgentState

logger = logging.getLogger("copilot.agents.visualization")


class VisualizationAgent:
    """Deterministic agent that assigns visualization configurations to results."""

    def __init__(self):
        self.chart_selector = ChartSelectorService()
        self.formatter = ResponseFormatterService()

    async def generate_visualization(self, state: AgentState) -> Dict[str, Any]:
        logger.info("Starting Visualization Agent")

        exec_res = state.get("execution_result")
        auto_visualize = state.get("auto_visualize", True)

        if not exec_res or not auto_visualize:
            chart_config = {"type": "table"}
        else:
            columns = exec_res.get("columns", [])
            rows = exec_res.get("rows", [])
            chart_config = self.chart_selector.determine_chart(columns, rows)

        logger.info(f"Selected chart type: {chart_config.get('type')}")
        state["visualization"] = chart_config
        formatted = self.formatter.format_response(state)

        return {
            "visualization": chart_config,
            "formatted_response": formatted,
        }
