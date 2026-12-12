import json
from unittest.mock import AsyncMock, MagicMock
from bson import ObjectId
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import memory as memory_mod
from app.agents import retriever as retriever_mod
from app.agents import sql_generator as sqlgen_mod
from app.api.v1 import chat as chat_mod
from app.api.v1 import execute as execute_mod
from app.connectors.mongo_connector import MongoConnector
from app.core.config import settings
from app.graph import nodes as nodes_mod
from app.main import app
from app.models.base import Base
from app.services import connection_manager as cm_mod
from app.tools.postgres import build_async_engine
from app.tools.sql_validator import SQLValidator


def test_sql_validator_write_modes():
    v = SQLValidator(dialect="postgres")
    assert v.validate("DELETE FROM customers WHERE id = 1", allow_writes=False)["valid"] is False

    res_ok = v.validate("UPDATE customers SET revenue = 100 WHERE id = 1", allow_writes=True)
    assert res_ok["valid"] is True
    assert res_ok["requires_confirmation"] is True
    assert res_ok["query_type"] == "UPDATE"
    assert res_ok["missing_where"] is False

    res_no_where = v.validate("DELETE FROM customers", allow_writes=True)
    assert res_no_where["valid"] is True
    assert res_no_where["missing_where"] is True

    assert v.validate("DROP TABLE customers", allow_writes=True)["valid"] is False
    assert v.validate("TRUNCATE TABLE customers", allow_writes=True)["valid"] is False


@pytest.mark.asyncio
async def test_crud_hitl_chat_confirm_reject_and_rollback(monkeypatch, tmp_path):
    meta_url = f"sqlite+aiosqlite:///{tmp_path / 'meta.db'}"
    target_url = f"sqlite+aiosqlite:///{tmp_path / 'target.db'}"

    meta_eng = build_async_engine(meta_url)
    target_eng = build_async_engine(target_url)

    async with meta_eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with target_eng.begin() as conn:
        await conn.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, revenue REAL)"))
        await conn.execute(
            text("INSERT INTO customers (id, name, revenue) VALUES (1, 'Acme', 150000.0), (2, 'Beta', 90000.0)")
        )

    session_maker = async_sessionmaker(meta_eng, class_=AsyncSession, expire_on_commit=False)
    for mod in (cm_mod, chat_mod, execute_mod, nodes_mod, memory_mod):
        monkeypatch.setattr(mod, "AsyncSessionLocal", session_maker)

    monkeypatch.setattr(settings, "API_AUTH_ENABLED", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ALLOW_SQLITE_CONNECTIONS", True)
    monkeypatch.setattr(settings, "CONNECTION_ENCRYPTION_KEY", "hitl-test-enc-key")

    async def fake_generate(prompt: str, temperature: float = 0.0, bypass_cache: bool = False):
        return {
            "text": json.dumps(
                {
                    "sql": "UPDATE customers SET revenue = 200000.0 WHERE id = 1",
                    "confidence": 0.98,
                    "tables_used": ["customers"],
                    "reasoning_summary": "Update Acme revenue to 200000.",
                    "assumptions": [],
                }
            ),
            "usage": {"input_tokens": 20, "output_tokens": 15},
        }

    monkeypatch.setattr(sqlgen_mod.gateway, "generate", AsyncMock(side_effect=fake_generate))
    monkeypatch.setattr(retriever_mod.EmbeddingProvider, "embed_text", AsyncMock(return_value=[0.1] * 1024))
    monkeypatch.setattr(retriever_mod.PineconeClient, "query", AsyncMock(return_value=[]))

    client = TestClient(app)

    # 1. Create a read-only connection first
    conn_res = client.post(
        "/api/v1/connections",
        json={"name": "Target SQLite", "connection_url": target_url, "read_only": True},
    )
    assert conn_res.status_code == 200
    cid = conn_res.json()["connection"]["id"]

    # 2. Ask AI to update -> HITL pauses without executing!
    chat_res = client.post(
        "/api/v1/chat",
        json={
            "question": "Update customer 1 revenue to 200000",
            "conversation_id": "hitl_sess_1",
            "connection_id": cid,
        },
    )
    assert chat_res.status_code == 200
    completed_payload = None
    for block in chat_res.text.split("\n\n"):
        if block.startswith("event: completed"):
            data_line = [ln for ln in block.splitlines() if ln.startswith("data:")][0]
            completed_payload = json.loads(data_line[5:].strip())
            break

    assert completed_payload is not None
    pa = completed_payload["pending_action"]
    assert pa["status"] == "pending"
    assert pa["operation_type"] == "UPDATE"
    assert pa["estimated_rows"] == 1
    assert pa["read_only_connection"] is True
    action_id = pa["action_id"]

    # Row MUST still be untouched
    async with target_eng.connect() as conn:
        rev = (await conn.execute(text("SELECT revenue FROM customers WHERE id = 1"))).scalar()
        assert rev == 150000.0

    # 3. Confirm fails while connection is read-only
    blocked_confirm = client.post(f"/api/v1/execute/confirm/{action_id}")
    assert blocked_confirm.status_code == 403

    # 4. Enable writes on connection via PATCH, then confirm!
    patch_res = client.patch(f"/api/v1/connections/{cid}", json={"read_only": False})
    assert patch_res.status_code == 200
    assert patch_res.json()["connection"]["read_only"] is False

    confirm_res = client.post(f"/api/v1/execute/confirm/{action_id}")
    assert confirm_res.status_code == 200
    assert confirm_res.json()["affected_rows"] == 1
    assert confirm_res.json()["rollback_available"] is True

    async with target_eng.connect() as conn:
        rev = (await conn.execute(text("SELECT revenue FROM customers WHERE id = 1"))).scalar()
        assert rev == 200000.0

    # 5. Rollback restores original 150000.0!
    rb_res = client.post(f"/api/v1/execute/rollback/{action_id}")
    assert rb_res.status_code == 200
    assert rb_res.json()["restored_rows"] == 1

    async with target_eng.connect() as conn:
        rev = (await conn.execute(text("SELECT revenue FROM customers WHERE id = 1"))).scalar()
        assert rev == 150000.0

    # 6. Manual DELETE propose -> confirm -> rollback restores deleted row!
    del_prop = client.post(
        "/api/v1/execute/propose",
        json={"sql": "DELETE FROM customers WHERE id = 2", "connection_id": cid},
    )
    assert del_prop.status_code == 200
    del_id = del_prop.json()["pending_action"]["action_id"]
    assert client.post(f"/api/v1/execute/confirm/{del_id}").status_code == 200

    async with target_eng.connect() as conn:
        cnt = (await conn.execute(text("SELECT COUNT(*) FROM customers"))).scalar()
        assert cnt == 1

    assert client.post(f"/api/v1/execute/rollback/{del_id}").status_code == 200
    async with target_eng.connect() as conn:
        cnt = (await conn.execute(text("SELECT COUNT(*) FROM customers"))).scalar()
        assert cnt == 2

    # 7. Reject cancels cleanly without modifying data
    ins_prop = client.post(
        "/api/v1/execute/propose",
        json={"sql": "INSERT INTO customers (id, name, revenue) VALUES (3, 'Gamma', 100.0)", "connection_id": cid},
    )
    ins_id = ins_prop.json()["pending_action"]["action_id"]
    rej_res = client.post(f"/api/v1/execute/reject/{ins_id}")
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "rejected"

    # 8. Multi-turn checkpoint isolation: analytics turn on same session must NOT inherit pending_action
    async def fake_select_gen(prompt: str, temperature: float = 0.0, bypass_cache: bool = False):
        return {
            "text": json.dumps(
                {
                    "sql": "SELECT name, revenue FROM customers LIMIT 5",
                    "confidence": 0.95,
                    "tables_used": ["customers"],
                    "reasoning_summary": "List customers.",
                    "assumptions": [],
                }
            ),
            "usage": {},
        }

    monkeypatch.setattr(sqlgen_mod.gateway, "generate", AsyncMock(side_effect=fake_select_gen))
    follow_up = client.post(
        "/api/v1/chat",
        json={
            "question": "Show top 5 customers by revenue",
            "conversation_id": "hitl_sess_1",
            "connection_id": cid,
        },
    )
    assert follow_up.status_code == 200
    follow_payload = None
    for block in follow_up.text.split("\n\n"):
        if block.startswith("event: completed"):
            data_line = [ln for ln in block.splitlines() if ln.startswith("data:")][0]
            follow_payload = json.loads(data_line[5:].strip())
            break
    assert follow_payload is not None
    assert follow_payload.get("pending_action") is None

    await cm_mod.connection_manager.delete_connection(cid, tenant_id="default")
    await target_eng.dispose()
    await meta_eng.dispose()


@pytest.mark.asyncio
async def test_mongo_write_backup_and_rollback(monkeypatch):
    conn = MongoConnector("mongodb://localhost:27017/shop")
    oid = ObjectId("650000000000000000000099")
    stored_docs = [{"_id": oid, "status": "pending", "amount": 50}]

    fake_coll = MagicMock()
    fake_cursor = MagicMock()
    fake_cursor.limit.return_value = list(stored_docs)
    fake_coll.find.return_value = fake_cursor
    fake_coll.delete_many.return_value = MagicMock(deleted_count=1)
    fake_coll.insert_many.return_value = MagicMock(inserted_ids=[oid])

    fake_db = MagicMock()
    fake_db.__getitem__.return_value = fake_coll
    fake_client = MagicMock()
    fake_client.__getitem__.return_value = fake_db
    monkeypatch.setattr(conn, "_client", lambda timeout_ms=5000, read_only=True: fake_client)

    del_q = json.dumps({"collection": "orders", "operation": "deleteMany", "filter": {"status": "pending"}})
    val = conn.validate(del_q, valid_schema={"orders": ["status"]}, strict_mode=True, allow_writes=True)
    assert val["valid"] is True
    assert val["requires_confirmation"] is True

    exec_res = await conn.execute_write(del_q, capture_backup=True)
    assert exec_res["affected_rows"] == 1
    assert len(exec_res["backup_rows"]) == 1

    rb_res = await conn.rollback_write(
        operation_type=exec_res["operation_type"],
        target_table="orders",
        backup_rows=exec_res["backup_rows"],
        primary_keys=["_id"],
    )
    assert rb_res["restored_rows"] == 1
    restored_arg = fake_coll.insert_many.call_args[0][0]
    assert restored_arg[0]["_id"] == oid
