import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1 import admin as admin_mod
from app.api.v1 import auth as auth_mod
from app.api.v1 import execute as execute_mod
from app.api.v1 import workspaces as ws_mod
from app.core.config import settings
from app.main import app
from app.models.base import Base
from app.services import audit_service as audit_mod
from app.services import connection_manager as cm_mod
from app.tools.postgres import build_async_engine


@pytest.mark.asyncio
async def test_explicit_invites_accept_decline_admin_hitl_and_monitor_only_superadmin(monkeypatch, tmp_path):
    meta_eng = build_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'gov_meta.db'}")
    target_url = f"sqlite+aiosqlite:///{tmp_path / 'gov_target.db'}"
    target_eng = build_async_engine(target_url)

    async with meta_eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with target_eng.begin() as conn:
        await conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, qty INTEGER)"))
        await conn.execute(text("INSERT INTO items (id, name, qty) VALUES (1, 'Widget', 10), (2, 'Gadget', 20)"))

    session_maker = async_sessionmaker(meta_eng, class_=AsyncSession, expire_on_commit=False)
    for mod in (auth_mod, ws_mod, execute_mod, admin_mod, audit_mod, cm_mod):
        monkeypatch.setattr(mod, "AsyncSessionLocal", session_maker)

    monkeypatch.setattr(settings, "API_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ALLOW_SQLITE_CONNECTIONS", True)
    monkeypatch.setattr(settings, "SUPER_ADMIN_EMAIL", "abc@gmail.com")
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "governance-test-secret-key-32-bytes")
    monkeypatch.setattr(settings, "CONNECTION_ENCRYPTION_KEY", "gov-enc-key")

    client = TestClient(app)

    # 1. First user (alice@gov.io) is workspace admin but NOT platform super-admin
    r_alice = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@gov.io", "password": "password123", "full_name": "Alice Admin"},
    )
    assert r_alice.status_code == 200
    alice = r_alice.json()
    assert alice["user"]["is_superuser"] is False
    assert alice["user"]["role"] == "admin"
    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}

    # Alice creates a writable target DB connection
    c_res = client.post(
        "/api/v1/connections",
        json={"name": "Gov Target", "connection_url": target_url, "read_only": False},
        headers=alice_headers,
    )
    assert c_res.status_code == 200
    cid = c_res.json()["connection"]["id"]

    # 2. Team Invite flow: Alice invites bob@gov.io as 'analyst' BEFORE Bob registers
    inv_res = client.post(
        "/api/v1/workspaces/default/members",
        json={"email": "bob@gov.io", "role": "analyst"},
        headers=alice_headers,
    )
    assert inv_res.status_code == 200
    assert inv_res.json()["status"] == "invited"
    invite_id = inv_res.json()["invite"]["id"]

    members_before = client.get("/api/v1/workspaces/default/members", headers=alice_headers).json()
    assert len(members_before["pending_invites"]) == 1

    # Bob registers -> receives the pending invite in his inbox and explicitly accepts it!
    r_bob = client.post(
        "/api/v1/auth/register",
        json={"email": "bob@gov.io", "password": "password123", "full_name": "Bob Analyst"},
    )
    assert r_bob.status_code == 200
    bob = r_bob.json()
    assert bob["user"]["is_superuser"] is False
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    bob_inbox = client.get("/api/v1/workspaces/invites/mine", headers=bob_headers).json()["invites"]
    assert len(bob_inbox) == 1
    assert bob_inbox[0]["workspace_id"] == "default"

    acc = client.post(f"/api/v1/workspaces/invites/{invite_id}/accept", headers=bob_headers)
    assert acc.status_code == 200
    assert acc.json()["role"] == "analyst"

    # Bob switches into Alice's 'default' workspace
    sw_bob = client.post("/api/v1/workspaces/default/switch", headers=bob_headers)
    assert sw_bob.status_code == 200
    assert sw_bob.json()["user"]["role"] == "analyst"
    bob_default_headers = {"Authorization": f"Bearer {sw_bob.json()['access_token']}"}

    members_after = client.get("/api/v1/workspaces/default/members", headers=alice_headers).json()
    assert len(members_after["pending_invites"]) == 0
    assert any(m["email"] == "bob@gov.io" and m["role"] == "analyst" for m in members_after["members"])

    # 3. Propose vs Approve separation:
    prop = client.post(
        "/api/v1/execute/propose",
        json={"sql": "UPDATE items SET qty = 99 WHERE id = 1", "connection_id": cid},
        headers=bob_default_headers,
    )
    assert prop.status_code == 200
    action_id = prop.json()["pending_action"]["action_id"]

    # Analyst cannot approve/execute or rollback -> 403
    assert client.post(f"/api/v1/execute/confirm/{action_id}", headers=bob_default_headers).status_code == 403

    # Admin approves & executes -> 200; analyst still gets 403 on rollback
    conf = client.post(f"/api/v1/execute/confirm/{action_id}", headers=alice_headers)
    assert conf.status_code == 200
    assert conf.json()["affected_rows"] == 1
    assert client.post(f"/api/v1/execute/rollback/{action_id}", headers=bob_default_headers).status_code == 403

    rb = client.post(f"/api/v1/execute/rollback/{action_id}", headers=alice_headers)
    assert rb.status_code == 200
    assert rb.json()["restored_rows"] == 1

    # 4. Role edit, last-admin protection, and member removal:
    bob_uid = bob["user"]["id"]
    alice_uid = alice["user"]["id"]
    assert (
        client.patch(
            f"/api/v1/workspaces/default/members/{bob_uid}",
            json={"role": "viewer"},
            headers=alice_headers,
        ).status_code
        == 200
    )
    sw_bob_viewer = client.post("/api/v1/workspaces/default/switch", headers=bob_headers)
    bob_viewer_headers = {"Authorization": f"Bearer {sw_bob_viewer.json()['access_token']}"}
    assert (
        client.post(
            "/api/v1/execute",
            json={"sql": "SELECT * FROM items", "connection_id": cid},
            headers=bob_viewer_headers,
        ).status_code
        == 403
    )

    assert (
        client.patch(
            f"/api/v1/workspaces/default/members/{alice_uid}",
            json={"role": "viewer"},
            headers=alice_headers,
        ).status_code
        == 400
    )
    assert client.delete(f"/api/v1/workspaces/default/members/{alice_uid}", headers=alice_headers).status_code == 400
    assert client.delete(f"/api/v1/workspaces/default/members/{bob_uid}", headers=alice_headers).status_code == 200

    # 5. abc@gmail.com registers -> becomes monitor-only Super-Admin!
    r_super = client.post(
        "/api/v1/auth/register",
        json={"email": "abc@gmail.com", "password": "password123", "full_name": "Platform Monitor"},
    )
    assert r_super.status_code == 200
    assert r_super.json()["user"]["is_superuser"] is True
    super_headers = {"Authorization": f"Bearer {r_super.json()['access_token']}"}

    # Alice & Bob are blocked from platform monitor endpoints
    assert client.get("/api/v1/admin/overview", headers=alice_headers).status_code == 403
    assert client.get("/api/v1/admin/overview", headers=bob_headers).status_code == 403

    # abc@gmail.com can monitor overview, users, and global audit stream
    ov = client.get("/api/v1/admin/overview", headers=super_headers)
    assert ov.status_code == 200
    assert ov.json()["metrics"]["total_users"] == 3
    assert client.get("/api/v1/admin/users", headers=super_headers).status_code == 200
    assert client.get("/api/v1/admin/audit/global", headers=super_headers).status_code == 200

    # Super-Admin is monitor-only: cannot mutate users or bypass workspace membership
    assert client.patch(f"/api/v1/admin/users/{bob_uid}", json={"is_active": False}, headers=super_headers).status_code in (404, 405)
    assert client.get("/api/v1/workspaces/default/members", headers=super_headers).status_code == 403

    # Decline invite flow test: Alice re-invites abc@gmail.com and abc@gmail.com declines it
    inv_super = client.post(
        "/api/v1/workspaces/default/members",
        json={"email": "abc@gmail.com", "role": "viewer"},
        headers=alice_headers,
    )
    assert inv_super.status_code == 200
    sup_inv_id = inv_super.json()["invite"]["id"]
    dec = client.post(f"/api/v1/workspaces/invites/{sup_inv_id}/decline", headers=super_headers)
    assert dec.status_code == 200
    assert client.get("/api/v1/workspaces/invites/mine", headers=super_headers).json()["invites"] == []

    await cm_mod.connection_manager.delete_connection(cid, tenant_id="default")
    await target_eng.dispose()
    await meta_eng.dispose()
