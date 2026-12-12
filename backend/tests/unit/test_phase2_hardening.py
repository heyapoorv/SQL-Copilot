from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1 import analytics as analytics_module
from app.core.config import settings
from app.gateway.cache import Cache
from app.gateway.gemini_provider import GeminiProvider
from app.graph.checkpointer import RedisCheckpointSaver
from app.main import app
from app.models.base import Base
from app.models.entities import QueryHistoryRecord, WorkflowLog
from app.tools.postgres import build_async_engine


@pytest.mark.asyncio
async def test_cache_bounded_memory_fallback():
    cache = Cache(ttl_seconds=60, max_memory_entries=2)
    cache._redis_disabled = True
    await cache.set("p1", "m", 0.0, {"text": "1"})
    await cache.set("p2", "m", 0.0, {"text": "2"})
    await cache.set("p3", "m", 0.0, {"text": "3"})

    assert len(cache._memory_store) == 2
    assert await cache.get("p1", "m", 0.0) is None
    assert (await cache.get("p3", "m", 0.0))["text"] == "3"


def test_gemini_provider_isolates_temperature_instances(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "dummy-key")
    provider = GeminiProvider()
    llm_zero = provider._get_llm(0.0)
    llm_warm = provider._get_llm(0.3)
    assert llm_zero is not llm_warm
    assert llm_zero.temperature == 0.0
    assert llm_warm.temperature == 0.3


@pytest.mark.asyncio
async def test_checkpoint_saver_roundtrip_without_redis():
    saver = RedisCheckpointSaver(max_local_threads=2)
    saver._redis = None
    cfg = {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}}
    cp = {
        "v": 1,
        "id": "cp1",
        "ts": datetime.now(timezone.utc).isoformat(),
        "channel_values": {"question": "hi"},
        "channel_versions": {"question": "1"},
        "versions_seen": {},
        "pending_sends": [],
    }
    await saver.aput(cfg, cp, {"source": "input", "step": 0, "writes": {}}, {"question": "1"})
    loaded = await saver.aget_tuple(cfg)
    assert loaded is not None
    assert loaded.checkpoint["id"] == "cp1"


@pytest.mark.asyncio
async def test_analytics_sql_aggregation_tenant_scoped(monkeypatch, tmp_path):
    db_eng = build_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'analytics.db'}")
    async with db_eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(db_eng, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(analytics_module, "AsyncSessionLocal", session_maker)
    monkeypatch.setattr(settings, "API_AUTH_ENABLED", False)

    async with session_maker() as session:
        async with session.begin():
            session.add(
                QueryHistoryRecord(
                    tenant_id="default",
                    session_id="s1",
                    question="count customers",
                    generated_sql="SELECT COUNT(*) FROM customers",
                    tables_used=["customers"],
                    validation_status="SAFE",
                    execution_time_ms=1200.0,
                    success=True,
                )
            )
            session.add(
                QueryHistoryRecord(
                    tenant_id="other_tenant",
                    session_id="s2",
                    question="other query",
                    generated_sql="SELECT * FROM orders",
                    tables_used=["orders"],
                    validation_status="UNSAFE",
                    execution_time_ms=9999.0,
                    success=False,
                )
            )
            session.add(
                WorkflowLog(
                    tenant_id="default",
                    session_id="s1",
                    intent="analytics",
                    node_name="responder",
                    status="Completed",
                    duration_ms=250,
                )
            )

    client = TestClient(app)
    dash = client.get("/api/v1/analytics/dashboard")
    assert dash.status_code == 200
    body = dash.json()
    assert body["metrics"][0]["val"] == "1"
    assert body["usedTables"] == [{"name": "customers", "queries": 1}]

    wf = client.get("/api/v1/analytics/workflow")
    assert wf.status_code == 200
    wf_body = wf.json()
    assert len(wf_body["activeWorkflows"]) == 1
    assert wf_body["agentPerformance"][0]["agent"] == "responder"

    await db_eng.dispose()
