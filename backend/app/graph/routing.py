import logging
from typing import Literal
from app.graph.state import AgentState

logger = logging.getLogger("copilot.graph.routing")


def route_after_planner(
    state: AgentState,
) -> Literal["analytics", "crud_write", "sql_helper", "schema_lookup", "direct_response"]:
    """Routes workflow after intent classification."""
    intent = state.get("intent", "unknown")
    if intent == "analytics":
        return "analytics"
    if intent == "crud_write":
        return "crud_write"
    if intent in ("explain_sql", "optimize_sql"):
        return "sql_helper"
    if intent == "schema_lookup":
        return "schema_lookup"
    return "direct_response"


def route_validation(
    state: AgentState,
) -> Literal["safe", "await_confirmation", "unsafe", "max_retries"]:
    """
    Conditional routing logic based on the validation result.
    Write intents route to HITL confirmation; reads route to executor.
    """
    logger.info("Evaluating route based on validation result.")
    if state.get("validation_result") == "SAFE":
        if state.get("intent") == "crud_write":
            return "await_confirmation"
        return "safe"

    attempt = state.get("repair_attempt", 0)
    if attempt >= 3:
        logger.error("Maximum repair attempts reached (3). Routing to responder.")
        return "max_retries"

    return "unsafe"
