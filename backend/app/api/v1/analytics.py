from collections import Counter
from datetime import datetime, timedelta, timezone
import logging
from fastapi import APIRouter, Depends
from sqlalchemy import case, desc, func, select
from app.core.security import AuthContext, get_current_auth
from app.models.entities import QueryHistoryRecord, WorkflowLog
from app.tools.postgres import AsyncSessionLocal

logger = logging.getLogger("copilot.api.analytics")
router = APIRouter()


@router.get("/dashboard")
async def get_dashboard_data(auth: AuthContext = Depends(get_current_auth)):
    """Returns SQL-aggregated telemetry metrics for the authenticated tenant."""
    total_queries = 0
    avg_response_ms = 0.0
    safe_count = 0
    success_count = 0
    day_counts = Counter()
    table_counts = Counter()

    today = datetime.now(timezone.utc).date()
    cutoff = datetime.combine(today - timedelta(days=6), datetime.min.time())

    try:
        async with AsyncSessionLocal() as session:
            agg_stmt = select(
                func.count(QueryHistoryRecord.id).label("total"),
                func.coalesce(func.avg(QueryHistoryRecord.execution_time_ms), 0.0).label("avg_ms"),
                func.coalesce(
                    func.sum(
                        case((QueryHistoryRecord.validation_status.in_(["SAFE"]) | QueryHistoryRecord.validation_status.is_(None), 1), else_=0)
                    ),
                    0,
                ).label("safe_cnt"),
                func.coalesce(
                    func.sum(case((QueryHistoryRecord.success.is_(True), 1), else_=0)),
                    0,
                ).label("ok_cnt"),
            ).where(QueryHistoryRecord.tenant_id == auth.tenant_id)

            agg_row = (await session.execute(agg_stmt)).one()
            total_queries = int(agg_row.total or 0)
            avg_response_ms = float(agg_row.avg_ms or 0.0)
            safe_count = int(agg_row.safe_cnt or 0)
            success_count = int(agg_row.ok_cnt or 0)

            recent_rows = (
                await session.execute(
                    select(QueryHistoryRecord.created_at, QueryHistoryRecord.tables_used)
                    .where(
                        QueryHistoryRecord.tenant_id == auth.tenant_id,
                        QueryHistoryRecord.created_at >= cutoff,
                    )
                    .order_by(desc(QueryHistoryRecord.created_at))
                    .limit(1000)
                )
            ).all()

            for created_at, tables_used in recent_rows:
                if created_at:
                    day_counts[created_at.strftime("%a")] += 1
                for tbl in tables_used or []:
                    table_counts[tbl] += 1
    except Exception as exc:
        logger.warning(f"Failed to compute dashboard metrics: {exc}")

    sql_accuracy = f"{round((safe_count / total_queries) * 100)}%" if total_queries else "—"
    success_rate = f"{round((success_count / total_queries) * 100)}%" if total_queries else "—"
    avg_time_str = f"{(avg_response_ms / 1000.0):.2f}s" if total_queries else "0.00s"

    days_order = [(today - timedelta(days=offset)).strftime("%a") for offset in range(6, -1, -1)]
    query_volume = [{"name": d, "queries": day_counts.get(d, 0)} for d in days_order]

    used_tables = [
        {"name": name, "queries": count}
        for name, count in table_counts.most_common(6)
    ]

    return {
        "metrics": [
            {"title": "Total Queries", "val": str(total_queries), "color": "text-primary"},
            {"title": "Avg Response Time", "val": avg_time_str, "color": "text-warning"},
            {"title": "SQL Accuracy", "val": sql_accuracy, "color": "text-accent"},
            {"title": "Successful Executions", "val": success_rate, "color": "text-success"},
        ],
        "queryVolume": query_volume,
        "usedTables": used_tables,
    }


@router.get("/workflow")
async def get_workflow_data(auth: AuthContext = Depends(get_current_auth)):
    """Returns recent tenant-scoped workflow traces and SQL-aggregated per-node metrics."""
    active_workflows = []
    agent_performance = []

    try:
        async with AsyncSessionLocal() as session:
            recent_logs = (
                await session.execute(
                    select(WorkflowLog)
                    .where(WorkflowLog.tenant_id == auth.tenant_id)
                    .order_by(desc(WorkflowLog.created_at))
                    .limit(40)
                )
            ).scalars().all()

            grouped = {}
            for log in recent_logs:
                if log.session_id not in grouped:
                    grouped[log.session_id] = {
                        "session_id": log.session_id,
                        "intent": log.intent or "analytics",
                        "latest_status": log.status,
                        "current_node": log.node_name,
                        "total_ms": 0,
                        "nodes": [],
                    }
                grouped[log.session_id]["total_ms"] += log.duration_ms
                grouped[log.session_id]["nodes"].append(
                    {
                        "node": log.node_name,
                        "status": log.status,
                        "duration_ms": log.duration_ms,
                    }
                )

            for item in list(grouped.values())[:6]:
                status = (
                    "Failed"
                    if item["latest_status"] == "Failed"
                    else "Completed"
                    if item["current_node"] == "responder"
                    else "Running"
                )
                active_workflows.append(
                    {
                        "id": item["session_id"],
                        "intent": item["intent"],
                        "status": status,
                        "time": f"{item['total_ms'] / 1000.0:.2f}s",
                        "current_node": item["current_node"],
                        "nodes": list(reversed(item["nodes"])),
                    }
                )

            node_agg_stmt = (
                select(
                    WorkflowLog.node_name,
                    func.count(WorkflowLog.id).label("total"),
                    func.coalesce(
                        func.sum(case((WorkflowLog.status == "Completed", 1), else_=0)),
                        0,
                    ).label("ok_cnt"),
                    func.coalesce(func.avg(WorkflowLog.duration_ms), 0.0).label("avg_ms"),
                )
                .where(WorkflowLog.tenant_id == auth.tenant_id)
                .group_by(WorkflowLog.node_name)
                .order_by(desc("avg_ms"))
            )
            for row in (await session.execute(node_agg_stmt)).all():
                total = int(row.total or 0)
                ok_cnt = int(row.ok_cnt or 0)
                agent_performance.append(
                    {
                        "agent": row.node_name,
                        "avgLatencyMs": int(round(float(row.avg_ms or 0.0))),
                        "successRate": round((ok_cnt / total) * 100) if total else 100,
                    }
                )
    except Exception as exc:
        logger.warning(f"Failed to compute workflow metrics: {exc}")

    return {
        "activeWorkflows": active_workflows,
        "agentPerformance": agent_performance,
    }
