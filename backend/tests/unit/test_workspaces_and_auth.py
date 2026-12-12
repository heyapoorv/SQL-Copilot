import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1 import auth as auth_mod
from app.api.v1 import rules as rules_mod
from app.api.v1 import workspaces as ws_mod
from app.core.config import settings
from app.main import app
from app.models.base import Base
from app.tools.postgres import build_async_engine


@pytest.mark.asyncio
async def test_workspace_creation_switching_isolation_and_invites(monkeypatch, tmp_path):
    meta_eng = build_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'ws_meta.db'}")
    async with meta_eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(meta_eng, class_=AsyncSession, expire_on_commit=False)
    for mod in (auth_mod, ws_mod, rules_mod):
        monkeypatch.setattr(mod, "AsyncSessionLocal", session_maker)

    monkeypatch.setattr(settings, "API_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "workspace-test-jwt-secret-key-32-chars")

    client = TestClient(app)

    # Protected routes reject unauthenticated calls
    assert client.get("/api/v1/workspaces").status_code == 401
    assert client.get("/api/v1/connections").status_code == 401

    # Register User 1 (Alice) -> gets Default Workspace
    r1 = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@ws.com", "password": "password123", "full_name": "Alice"},
    )
    assert r1.status_code == 200
    alice_token = r1.json()["access_token"]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    assert len(r1.json()["workspaces"]) == 1

    # Register User 2 (Bob) -> gets isolated workspace
    r2 = client.post(
        "/api/v1/auth/register",
        json={"email": "bob@ws.com", "password": "password123", "full_name": "Bob"},
    )
    assert r2.status_code == 200
    bob_token = r2.json()["access_token"]
    bob_headers = {"Authorization": f"Bearer {bob_token}"}

    # Alice creates a new workspace "Finance" and switches into it
    c_ws = client.post("/api/v1/workspaces", json={"name": "Finance"}, headers=alice_headers)
    assert c_ws.status_code == 200
    finance_id = c_ws.json()["workspace"]["id"]

    sw = client.post(f"/api/v1/workspaces/{finance_id}/switch", headers=alice_headers)
    assert sw.status_code == 200
    alice_finance_headers = {"Authorization": f"Bearer {sw.json()['access_token']}"}

    # Rule created in Finance workspace is isolated from Default Workspace
    client.post(
        "/api/v1/rules",
        json={"connection_id": "default", "title": "Finance Rule", "rule_text": "Only settled"},
        headers=alice_finance_headers,
    )
    rules_in_finance = client.get("/api/v1/rules", headers=alice_finance_headers).json()["rules"]
    assert len(rules_in_finance) == 1

    rules_in_default = client.get("/api/v1/rules", headers=alice_headers).json()["rules"]
    assert len(rules_in_default) == 0

    # Rename Finance workspace
    ren = client.patch(
        f"/api/v1/workspaces/{finance_id}",
        json={"name": "Finance Analytics"},
        headers=alice_finance_headers,
    )
    assert ren.status_code == 200
    assert ren.json()["workspace"]["name"] == "Finance Analytics"

    # Alice invites Bob to Finance Analytics as analyst -> Bob receives pending invite & accepts it
    inv = client.post(
        f"/api/v1/workspaces/{finance_id}/members",
        json={"email": "bob@ws.com", "role": "analyst"},
        headers=alice_finance_headers,
    )
    assert inv.status_code == 200
    assert inv.json()["status"] == "invited"
    invite_id = inv.json()["invite"]["id"]

    bob_invites = client.get("/api/v1/workspaces/invites/mine", headers=bob_headers).json()["invites"]
    assert len(bob_invites) == 1
    assert bob_invites[0]["workspace_id"] == finance_id

    acc = client.post(f"/api/v1/workspaces/invites/{invite_id}/accept", headers=bob_headers)
    assert acc.status_code == 200

    # Bob switches into Finance Analytics and sees the Finance Rule
    bob_sw = client.post(f"/api/v1/workspaces/{finance_id}/switch", headers=bob_headers)
    assert bob_sw.status_code == 200
    bob_finance_headers = {"Authorization": f"Bearer {bob_sw.json()['access_token']}"}
    bob_rules = client.get("/api/v1/rules", headers=bob_finance_headers).json()["rules"]
    assert len(bob_rules) == 1
    assert bob_rules[0]["title"] == "Finance Rule"

    await meta_eng.dispose()
