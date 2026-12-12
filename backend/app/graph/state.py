from typing import TypedDict, Optional, List, Dict, Any


class AgentState(TypedDict, total=False):
    """Strongly typed LangGraph state representing the execution context."""

    question: str
    original_question: str
    intent: Optional[str]
    dialect: str
    tenant_id: str
    user_id: str
    connection_id: Optional[str]
    strict_mode: bool
    auto_visualize: bool
    chat_history: List[Dict[str, Any]]
    schema_context: Optional[str]
    retrieved_context: Optional[str]
    business_rules: Optional[str]
    generated_sql: Optional[str]
    validated_sql: Optional[str]
    validation_result: Optional[str]
    execution_result: Optional[Dict[str, Any]]
    pending_action: Optional[Dict[str, Any]]
    visualization: Optional[Dict[str, Any]]
    business_insights: Optional[str]
    insights: Optional[Dict[str, Any]]
    assistant_message: Optional[str]
    execution_time: float
    token_usage: Dict[str, int]
    metadata: Dict[str, Any]
    error: Optional[str]
    repair_attempt: int
    repair_history: List[Dict[str, Any]]
    formatted_response: Optional[Dict[str, Any]]
