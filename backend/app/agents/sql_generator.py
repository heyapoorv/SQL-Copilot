import json
import logging
import re
from typing import Any, AsyncGenerator, Dict
from app.gateway.gateway import gateway
from app.prompts.sql_generation_prompt import SQLGenerationPrompt
from app.graph.state import AgentState

logger = logging.getLogger("copilot.agents.sql_generator")


class SQLGeneratorAgent:
    """Generates, explains, or optimizes SQL queries based on natural language and retrieved schema context."""

    def __init__(self):
        self.prompt_builder = SQLGenerationPrompt()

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
        raise json.JSONDecodeError("No JSON object found", raw_text, 0)

    async def generate_sql(self, state: AgentState) -> Dict[str, Any]:
        dialect = state.get("dialect") or state.get("metadata", {}).get("dialect", "postgresql")
        intent = state.get("intent", "analytics")
        logger.info(f"Generating SQL (intent={intent}, dialect={dialect})")

        question = state.get("question", "")
        chat_history = json.dumps(state.get("chat_history", []))
        retrieved_context = state.get("retrieved_context") or state.get("schema_context") or "[]"
        business_rules = state.get("business_rules") or "None"

        if intent in ("explain_sql", "optimize_sql"):
            prompt = self.prompt_builder.build_helper_prompt(
                intent=intent,
                question=question,
                chat_history=chat_history,
                retrieved_context=retrieved_context,
                dialect=dialect,
            )
        elif intent == "crud_write":
            prompt = self.prompt_builder.build_write_prompt(
                question=question,
                chat_history=chat_history,
                retrieved_context=retrieved_context,
                business_rules=business_rules,
                dialect=dialect,
            )
        else:
            prompt = self.prompt_builder.build_prompt(
                question=question,
                chat_history=chat_history,
                retrieved_context=retrieved_context,
                business_rules=business_rules,
                dialect=dialect,
            )

        response = await gateway.generate(prompt, temperature=0.1)
        raw_text = response["text"]

        try:
            parsed_json = self._parse_json(raw_text)
        except json.JSONDecodeError:
            logger.warning(f"Failed to decode JSON from Gemini, using fallback. Raw: {raw_text[:200]}")
            parsed_json = {
                "sql": "" if intent in ("explain_sql", "optimize_sql") else raw_text.replace("\n", " ").strip(),
                "explanation": raw_text if intent in ("explain_sql", "optimize_sql") else "",
                "confidence": 0.0,
                "tables_used": [],
                "reasoning_summary": "Parsing fallback",
                "assumptions": ["Failed to output valid JSON"],
            }

        return {
            "generated_sql": parsed_json.get("sql", ""),
            "explanation": parsed_json.get("explanation") or parsed_json.get("reasoning_summary", ""),
            "confidence": parsed_json.get("confidence", 0.0),
            "token_usage": response.get("usage", {}),
            "metadata": {
                "reasoning": parsed_json.get("reasoning_summary") or parsed_json.get("explanation", ""),
                "tables_used": parsed_json.get("tables_used", []),
                "assumptions": parsed_json.get("assumptions", []),
            },
        }

    async def stream_sql(self, state: AgentState) -> AsyncGenerator[str, None]:
        dialect = state.get("dialect") or state.get("metadata", {}).get("dialect", "postgresql")
        question = state.get("question", "")
        chat_history = json.dumps(state.get("chat_history", []))
        retrieved_context = state.get("retrieved_context") or state.get("schema_context") or "[]"

        prompt = self.prompt_builder.build_prompt(
            question=question,
            chat_history=chat_history,
            retrieved_context=retrieved_context,
            dialect=dialect,
        )

        async for chunk in gateway.stream(prompt, temperature=0.1):
            yield chunk
