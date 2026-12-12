import json
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import insight_agent as insight_mod
from app.agents import memory as memory_mod
from app.agents import retriever as retriever_mod
from app.agents import sql_generator as sqlgen_mod
from app.api.v1 import analytics as analytics_mod
from app.api.v1 import chat as chat_mod
from app.api.v1 import health as health_mod
from app.api.v1 import history as history_mod
from app.api.v1 import schema as schema_mod
from app.core.config import settings
from app.main import app
from app.models.base import Base
from app.services import connection_manager as cm_mod
from app.services import indexing_service as idx_mod
from app.tools.postgres import build_async_engine


@pytest.mark.asyncio
async def test_end_to_end_api_and_chat_workflow(monkeypatch, tmp_path):
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'integration.db'}"
    eng = build_async_engine(db_url)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text("INSERT INTO customers (id, name, revenue) VALUES (1, 'Acme Corp', 150000.00), (2, 'Beta LLC', 90000.00)")
        )
        await conn.execute(
            text("INSERT INTO orders (id, customer_id, amount) VALUES (1, 1, 2500.00), (2, 2, 1200.00)")
        )

    session_maker = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)

    # Point app & modules to isolated SQLite test DB
    for mod in (cm_mod, chat_mod, history_mod, analytics_mod, schema_mod, idx_mod, memory_mod):
        monkeypatch.setattr(mod, "AsyncSessionLocal", session_maker)
    monkeypatch.setattr(health_mod, "engine", eng)

    mgr = cm_mod.connection_manager
    orig_default_engine = mgr._engines["default"]
    orig_default_url = mgr._urls["default"]
    mgr._engines["default"] = eng
    mgr._urls["default"] = db_url

    monkeypatch.setattr(settings, "API_AUTH_ENABLED", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")

    async def fake_generate(prompt: str, temperature: float = 0.0, bypass_cache: bool = False):
        if "Business Intelligence Expert" in prompt:
            return {
                "text": json.dumps(
                    {
                        "summary": "Acme Corp leads revenue at $150,000.",
                        "key_findings": ["Acme Corp is #1 by revenue"],
                        "recommendations": ["Prioritize Acme Corp account expansion"],
                    }
                ),
                "usage": {"input_tokens": 20, "output_tokens": 15},
            }
        return {
            "text": json.dumps(
                {
                    "sql": "SELECT name, revenue FROM customers ORDER BY revenue DESC LIMIT 5",
                    "confidence": 0.96,
                    "tables_used": ["customers"],
                    "reasoning_summary": "Ordered customers by revenue descending.",
                    "assumptions": [],
                }
            ),
            "usage": {"input_tokens": 30, "output_tokens": 20},
        }

    monkeypatch.setattr(sqlgen_mod.gateway, "generate", AsyncMock(side_effect=fake_generate))
    monkeypatch.setattr(insight_mod.gateway, "generate", AsyncMock(side_effect=fake_generate))
    monkeypatch.setattr(retriever_mod.EmbeddingProvider, "embed_text", AsyncMock(return_value=[0.1] * 1024))
    monkeypatch.setattr(retriever_mod.PineconeClient, "query", AsyncMock(return_value=[]))

    try:
        client = TestClient(app)

        # 1. Health & Readiness
        assert client.get("/api/v1/health").json()["database_connected"] is True
        assert client.get("/api/v1/health/ready").status_code == 200

        # 2. Schema inspection & table preview
        tables = client.get("/api/v1/schema/tables").json()
        assert any(t["name"] == "customers" for t in tables)
        preview = client.get("/api/v1/schema/data/customers").json()
        assert len(preview["rows"]) == 2

        # 3. Validate & Execute
        safe_exec = client.post("/api/v1/execute", json={"sql": "SELECT name FROM customers LIMIT 1"}).json()
        assert safe_exec["success"] is True
        assert len(safe_exec["data"]["rows"]) == 1

        unsafe_exec = client.post("/api/v1/execute", json={"sql": "DELETE FROM customers"}).json()
        assert unsafe_exec["success"] is False

        # 4. End-to-end SSE Chat workflow
        resp = client.post(
            "/api/v1/chat",
            json={
                "question": "Show top customers by revenue",
                "conversation_id": "integ_sess_1",
                "connection_id": "default",
                "dialect": "sqlite",
            },
        )
        assert resp.status_code == 200
        assert "event: completed" in resp.text

        completed_payload = None
        for block in resp.text.split("\n\n"):
            if block.startswith("event: completed"):
                data_line = [ln for ln in block.splitlines() if ln.startswith("data:")][0]
                completed_payload = json.loads(data_line[5:].strip())
                break

        assert completed_payload is not None
        assert completed_payload["success"] is True
        assert len(completed_payload["data"]) == 2
        assert completed_payload["data"][0]["name"] == "Acme Corp"
        assert "Acme Corp" in completed_payload["insights"]["summary"]

        # 5. History & Analytics reflect the run
        hist_all = client.get("/api/v1/history/all").json()
        assert any(s["session_id"] == "integ_sess_1" for s in hist_all["sessions"])

        dash = client.get("/api/v1/analytics/dashboard").json()
        assert int(dash["metrics"][0]["val"]) >= 1

        # 6. Delete history
        del_res = client.delete("/api/v1/history/integ_sess_1").json()
        assert del_res["deleted"] is True
    finally:
        mgr._engines["default"] = orig_default_engine
        mgr._urls["default"] = orig_default_url
        await eng.dispose()
