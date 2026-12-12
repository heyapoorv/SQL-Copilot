import decimal
import json
import logging
import re
from typing import Any, Dict, List
from app.gateway.gateway import gateway
from app.prompts.insight_prompt import InsightPrompt
from app.graph.state import AgentState

logger = logging.getLogger("copilot.agents.insight")


class InsightAgent:
    """Generates business insights from execution results."""

    def __init__(self):
        self.prompt_builder = InsightPrompt()

    def _summarize_data(self, columns: List[str], rows: List[Dict[str, Any]]) -> str:
        """Creates a statistical summary instead of sending raw rows to LLM."""
        if not rows:
            return "No data returned."

        summary_stats: Dict[str, Any] = {
            "row_count": len(rows),
            "columns": columns,
            "aggregations": {},
        }

        for col in columns:
            numeric_values = []
            for r in rows:
                val = r.get(col)
                if isinstance(val, (int, float, decimal.Decimal)) and not isinstance(val, bool):
                    numeric_values.append(float(val))
            if numeric_values:
                summary_stats["aggregations"][col] = {
                    "min": min(numeric_values),
                    "max": max(numeric_values),
                    "avg": round(sum(numeric_values) / len(numeric_values), 2),
                }

        if not summary_stats["aggregations"] and columns:
            first_col = columns[0]
            vals = [str(r.get(first_col)) for r in rows]
            summary_stats["top_categories"] = list(dict.fromkeys(vals))[:5]

        return json.dumps(summary_stats)

    @staticmethod
    def _parse_json(raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        start_idx = cleaned.find("{")
        end_idx = cleaned.rfind("}")
        if start_idx != -1 and end_idx != -1:
            return json.loads(cleaned[start_idx : end_idx + 1])
        return json.loads(cleaned)

    async def generate_insights(self, state: AgentState) -> Dict[str, Any]:
        logger.info("Starting Insight Agent")

        exec_res = state.get("execution_result") or {}
        if not exec_res or not exec_res.get("rows"):
            empty_payload = {
                "summary": "The query executed successfully but returned no matching rows.",
                "key_findings": [],
                "recommendations": [],
            }
            return empty_payload

        question = state.get("question", "")
        intent = state.get("intent", "analytics")
        visualization = json.dumps(state.get("visualization", {}))
        data_summary = self._summarize_data(exec_res.get("columns", []), exec_res.get("rows", []))

        prompt = self.prompt_builder.build_prompt(
            question=question,
            intent=intent,
            data_summary=data_summary,
            visualization=visualization,
        )

        try:
            response = await gateway.generate(prompt, temperature=0.3)
            parsed_json = self._parse_json(response["text"])
            return {
                "summary": parsed_json.get("summary", ""),
                "key_findings": parsed_json.get("key_findings", []),
                "recommendations": parsed_json.get("recommendations", []),
                "token_usage": response.get("usage", {}),
            }
        except Exception as e:
            logger.warning(f"Insight generation fallback due to error: {e}")
            row_count = len(exec_res.get("rows", []))
            return {
                "summary": f"Returned {row_count} row(s) across {len(exec_res.get('columns', []))} column(s).",
                "key_findings": [],
                "recommendations": [],
            }
