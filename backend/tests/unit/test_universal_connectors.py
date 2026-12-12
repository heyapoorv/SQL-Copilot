import json
from unittest.mock import MagicMock
from bson import ObjectId
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1 import auth as auth_mod
from app.api.v1 import chat as chat_mod
from app.api.v1 import rules as rules_mod
from app.api.v1 import schema as schema_mod
from app.connectors.mongo_connector import MongoConnector
from app.connectors.sql_connector import SQLAlchemyConnector
from app.core.config import settings
from app.main import app
from app.models.base import Base
from app.services import connection_manager as cm_mod
from app.tools.postgres import build_async_engine, get_dialect_from_url


def test_mongo_mql_validator_allows_safe_and_blocks_dangerous():
    conn = MongoConnector("mongodb://localhost:27017/shop")

    safe_q = json.dumps(
        {
            "collection": "orders",
            "pipeline": [
                {"$match": {"status": "paid"}},
                {"$group": {"_id": "$customer_id", "total": {"$sum": "$amount"}}},
                {"$sort": {"total": -1}},
                {"$limit": 10},
            ],
        }
    )
    res = conn.validate(safe_q, valid_schema={"orders": ["status", "amount"]}, strict_mode=True)
    assert res["valid"] is True
    assert res["status"] == "SAFE"

    for bad_stage in (
        {"$out": "stolen"},
        {"$merge": {"into": "other"}},
        {"$match": {"$where": "this.a > 1"}},
        {"$addFields": {"x": {"$function": {"body": "function(){return 1}", "args": [], "lang": "js"}}}},
    ):
        bad_q = json.dumps({"collection": "orders", "pipeline": [bad_stage]})
        bad_res = conn.validate(bad_q, valid_schema={"orders": ["status"]}, strict_mode=True)
        assert bad_res["valid"] is False
        assert bad_res["status"] == "UNSAFE"


@pytest.mark.asyncio
async def test_mongo_execute_flattens_nested_docs(monkeypatch):
    conn = MongoConnector("mongodb://localhost:27017/shop")
    fake_docs = [
        {
            "_id": ObjectId("650000000000000000000001"),
            "status": "paid",
            "customer": {"name": "Acme", "tier": "enterprise"},
            "amount": 500,
        }
    ]
    fake_coll = MagicMock()
    fake_coll.aggregate.return_value = fake_docs
    fake_db = MagicMock()
    fake_db.__getitem__.return_value = fake_coll
    fake_client = MagicMock()
    fake_client.__getitem__.return_value = fake_db

    monkeypatch.setattr(conn, "_client", lambda timeout_ms=5000, read_only=True: fake_client)

    q = json.dumps({"collection": "orders", "pipeline": [{"$limit": 5}]})
    result = await conn.execute(q)
    assert "customer.name" in result["columns"]
    assert result["rows"][0]["customer.name"] == "Acme"
    assert result["rows"][0]["_id"] == "650000000000000000000001"


@pytest.mark.asyncio
async def test_sql_connector_samples_and_mysql_dialect(tmp_path):
    assert get_dialect_from_url("mysql+aiomysql://u:p@localhost:3306/app") == "mysql"
    assert get_dialect_from_url("mongodb+srv://u:p@cluster.example.com/app") == "mongodb"
    assert get_dialect_from_url("duckdb:///./test.duckdb") == "duckdb"

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'sample.db'}"
    eng = build_async_engine(db_url)
    async with eng.begin() as conn:
        await conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, status VARCHAR(32))"))
        await conn.execute(text("INSERT INTO items (id, status) VALUES (1, 'paid'), (2, 'pending')"))

    connector = SQLAlchemyConnector(db_url, fixed_engine=eng)
    meta = await connector.inspect_schema(include_samples=True)
    status_col = [c for c in meta["items"]["columns"] if c["name"] == "status"][0]
    assert set(status_col["samples"]) == {"paid", "pending"}
    await eng.dispose()


@pytest.mark.asyncio
async def test_csv_upload_duckdb_auth_and_business_rules(monkeypatch, tmp_path):
    meta_eng = build_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'meta.db'}")
    async with meta_eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(meta_eng, class_=AsyncSession, expire_on_commit=False)
    for mod in (cm_mod, auth_mod, rules_mod, chat_mod, schema_mod):
        monkeypatch.setattr(mod, "AsyncSessionLocal", session_maker)

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "API_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "universal-test-jwt-secret-key-32-chars")
    monkeypatch.setattr(settings, "CONNECTION_ENCRYPTION_KEY", "universal-test-enc-key")

    client = TestClient(app)

    # 1. Register & Login
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "password123", "full_name": "Alice"},
    )
    assert reg.status_code == 200
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # 2. Upload CSV into DuckDB
    csv_content = b"region,sales\nNorth,1200\nSouth,850\n"
    up = client.post(
        "/api/v1/connections/upload",
        files={"file": ("quarterly_sales.csv", csv_content, "text/csv")},
        data={"name": "Quarterly Sales"},
        headers=headers,
    )
    assert up.status_code == 200
    up_body = up.json()
    assert up_body["connection"]["dialect"] == "duckdb"
    assert up_body["row_count"] == 2
    cid = up_body["connection"]["id"]

    # 3. Inspect DuckDB table & Execute SQL
    tbls = client.get(f"/api/v1/schema/tables?connection_id={cid}", headers=headers)
    assert tbls.status_code == 200
    assert tbls.json()[0]["name"] == "quarterly_sales"

    exec_ok = client.post(
        "/api/v1/execute",
        json={"sql": "SELECT region, sales FROM quarterly_sales ORDER BY sales DESC", "connection_id": cid},
        headers=headers,
    )
    assert exec_ok.status_code == 200
    assert exec_ok.json()["success"] is True
    assert exec_ok.json()["data"]["rows"][0]["region"] == "North"

    exec_bad = client.post(
        "/api/v1/execute",
        json={"sql": "DROP TABLE quarterly_sales", "connection_id": cid},
        headers=headers,
    )
    assert exec_bad.json()["success"] is False

    # 3b. End-to-end /chat stream on DuckDB connection (verifies get_connector fix)
    from unittest.mock import AsyncMock
    from app.agents import insight_agent as insight_mod
    from app.agents import retriever as retriever_mod
    from app.agents import sql_generator as sqlgen_mod

    async def fake_duck_gen(prompt: str, temperature: float = 0.0, bypass_cache: bool = False):
        if "Business Intelligence Expert" in prompt:
            return {"text": json.dumps({"summary": "North leads.", "key_findings": [], "recommendations": []}), "usage": {}}
        return {
            "text": json.dumps({"sql": "SELECT region, sales FROM quarterly_sales ORDER BY sales DESC LIMIT 5", "confidence": 0.95, "tables_used": ["quarterly_sales"], "reasoning_summary": "ok", "assumptions": []}),
            "usage": {},
        }

    monkeypatch.setattr(sqlgen_mod.gateway, "generate", AsyncMock(side_effect=fake_duck_gen))
    monkeypatch.setattr(insight_mod.gateway, "generate", AsyncMock(side_effect=fake_duck_gen))
    monkeypatch.setattr(retriever_mod.EmbeddingProvider, "embed_text", AsyncMock(return_value=[0.1] * 1024))
    monkeypatch.setattr(retriever_mod.PineconeClient, "query", AsyncMock(return_value=[]))

    duck_chat = client.post(
        "/api/v1/chat",
        json={"question": "Show top region by sales", "conversation_id": "duck_s1", "connection_id": cid},
        headers=headers,
    )
    assert duck_chat.status_code == 200
    assert "event: completed" in duck_chat.text
    assert "North" in duck_chat.text

    # 4. Business Rules CRUD & loader
    rule_res = client.post(
        "/api/v1/rules",
        json={"connection_id": cid, "title": "Exclude South", "rule_text": "Filter WHERE region <> 'South'"},
        headers=headers,
    )
    assert rule_res.status_code == 200
    rid = rule_res.json()["rule"]["id"]

    loaded_rules = await chat_mod._load_business_rules("default", cid)
    assert "Exclude South" in loaded_rules

    del_rule = client.delete(f"/api/v1/rules/{rid}", headers=headers)
    assert del_rule.status_code == 200

    await meta_eng.dispose()
