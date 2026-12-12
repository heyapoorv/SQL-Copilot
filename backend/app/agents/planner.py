import json
import logging
import re
from typing import Any, Dict, List
from app.gateway.gateway import gateway

logger = logging.getLogger("copilot.agents.planner")


class PlannerAgent:
    """Hybrid rule-based (word-boundary) and LLM-fallback intent classifier."""

    def __init__(self):
        self.rules: Dict[str, List[str]] = {
            "explain_sql": ["explain", "what does this sql do", "what does this query do"],
            "optimize_sql": ["optimize", "improve this query", "speed up", "tune query"],
            "crud_write": [
                "insert",
                "update",
                "delete",
                "modify",
                "add row",
                "add record",
                "add new",
                "add a new",
                "add customer",
                "add order",
                "add user",
                "add item",
                "add entry",
                "create row",
                "create record",
                "create new",
                "create a new",
                "remove row",
                "remove record",
                "remove customer",
                "remove order",
                "edit row",
                "edit record",
                "change value",
                "set value",
            ],
            "schema_lookup": [
                "what tables",
                "show tables",
                "list tables",
                "show columns",
                "describe table",
                "database schema",
                "schema",
            ],
            "analytics": [
                "show",
                "how many",
                "count",
                "average",
                "avg",
                "sum",
                "total",
                "top",
                "bottom",
                "sales",
                "revenue",
                "compare",
                "list",
                "find",
                "select",
                "trend",
                "highest",
                "lowest",
                "customers",
                "orders",
            ],
            "greetings": ["hello", "hi", "hey", "good morning", "good evening"],
            "help": ["help", "what can you do", "capabilities"],
        }

    @staticmethod
    def _matches_keyword(text: str, keyword: str) -> bool:
        pattern = r"\b" + re.escape(keyword.lower()) + r"\b"
        return re.search(pattern, text) is not None

    @staticmethod
    def _extract_json(raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        start_idx = cleaned.find("{")
        end_idx = cleaned.rfind("}")
        if start_idx != -1 and end_idx != -1:
            return json.loads(cleaned[start_idx : end_idx + 1])
        return json.loads(cleaned)

    async def determine_intent(self, question: str) -> Dict[str, Any]:
        q_lower = question.lower().strip()

        # 1. Word-boundary rule-based classification
        for intent, keywords in self.rules.items():
            if any(self._matches_keyword(q_lower, kw) for kw in keywords):
                logger.info(f"Rule-based classification matched: {intent}")
                return {"intent": intent, "confidence": 0.95}

        # 2. LLM Fallback
        logger.info("Rules failed to classify, falling back to Model Gateway.")
        allowed = list(self.rules.keys()) + ["unknown"]
        prompt = (
            f"Classify the user's intent for: {json.dumps(question)}. "
            f"Allowed intents: {allowed}. "
            "Use 'crud_write' for inserting, creating, updating, modifying, or deleting database records; "
            "use 'analytics' for read-only SELECT queries and data questions. "
            'Return ONLY valid JSON: {"intent": "<value>", "confidence": 0.8}.'
        )

        try:
            response = await gateway.generate(prompt, temperature=0.0)
            result = self._extract_json(response["text"])
            intent = result.get("intent", "unknown")
            if intent not in allowed:
                intent = "unknown"
            return {"intent": intent, "confidence": float(result.get("confidence", 0.5))}
        except Exception as e:
            logger.error(f"Failed to parse LLM planner response: {e}")
            return {"intent": "unknown", "confidence": 0.0}
