import logging
from langgraph.graph import END, StateGraph
from app.graph.checkpointer import RedisCheckpointSaver
from app.graph.nodes import (
    ConfirmationNode,
    ExecutorNode,
    InsightNode,
    MemoryNode,
    PlannerNode,
    RepairNode,
    ResponderNode,
    RetrieverNode,
    SQLGeneratorNode,
    SchemaAgentNode,
    ValidatorNode,
    VisualizationNode,
)
from app.graph.routing import route_after_planner, route_validation
from app.graph.state import AgentState

logger = logging.getLogger("copilot.graph")


def build_graph():
    """Constructs the StateGraph with intent branching, SQL repair loop, HITL confirmation, and responder."""

    workflow = StateGraph(AgentState)

    planner = PlannerNode()
    schema_agent = SchemaAgentNode()
    retriever = RetrieverNode()
    memory = MemoryNode()
    sql_generator = SQLGeneratorNode()
    validator = ValidatorNode()
    repair = RepairNode()
    confirmation = ConfirmationNode()
    executor = ExecutorNode()
    visualization = VisualizationNode()
    insight = InsightNode()
    responder = ResponderNode()

    workflow.add_node("planner", planner.run)
    workflow.add_node("schema_agent", schema_agent.run)
    workflow.add_node("retriever", retriever.run)
    workflow.add_node("memory", memory.run)
    workflow.add_node("sql_generator", sql_generator.run)
    workflow.add_node("validator", validator.run)
    workflow.add_node("repair", repair.run)
    workflow.add_node("confirmation", confirmation.run)
    workflow.add_node("executor", executor.run)
    workflow.add_node("visualization", visualization.run)
    workflow.add_node("insight", insight.run)
    workflow.add_node("responder", responder.run)

    workflow.set_entry_point("planner")

    workflow.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "analytics": "schema_agent",
            "crud_write": "schema_agent",
            "sql_helper": "schema_agent",
            "schema_lookup": "schema_agent",
            "direct_response": "responder",
        },
    )

    def route_after_schema(state: AgentState) -> str:
        intent = state.get("intent", "unknown")
        if intent == "schema_lookup":
            return "responder"
        if intent in ("explain_sql", "optimize_sql"):
            return "sql_generator"
        return "retriever"

    workflow.add_conditional_edges(
        "schema_agent",
        route_after_schema,
        {
            "retriever": "retriever",
            "sql_generator": "sql_generator",
            "responder": "responder",
        },
    )

    workflow.add_edge("retriever", "memory")
    workflow.add_edge("memory", "sql_generator")

    def route_after_sql_gen(state: AgentState) -> str:
        if state.get("intent") in ("analytics", "crud_write"):
            return "validator"
        return "responder"

    workflow.add_conditional_edges(
        "sql_generator",
        route_after_sql_gen,
        {
            "validator": "validator",
            "responder": "responder",
        },
    )

    workflow.add_conditional_edges(
        "validator",
        route_validation,
        {
            "safe": "executor",
            "await_confirmation": "confirmation",
            "unsafe": "repair",
            "max_retries": "responder",
        },
    )

    workflow.add_edge("repair", "validator")
    workflow.add_edge("confirmation", "responder")
    workflow.add_edge("executor", "visualization")
    workflow.add_edge("visualization", "insight")
    workflow.add_edge("insight", "responder")
    workflow.add_edge("responder", END)

    checkpointer = RedisCheckpointSaver()
    app_graph = workflow.compile(checkpointer=checkpointer)
    logger.info("LangGraph orchestration layer compiled successfully")
    return app_graph


app_graph = build_graph()
