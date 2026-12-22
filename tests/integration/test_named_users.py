"""Named users against a real database: bootstrap, personal keys, signed reviews, admin rules."""
import io
from datetime import datetime, timezone

import pytest

pytestmark = pytest.mark.integration

API = "/api/v1"


@pytest.fixture
def no_service_keys(monkeypatch):
    from src.auth import dependencies
    from src.config import settings

    monkeypatch.setattr(settings, "api_keys", "{}")
    dependencies._key_map.cache_clear()
    yield
    dependencies._key_map.cache_clear()


async def _alert_with_item(session):
    from src.models.document import ChangeType, RegulatoryChange, RegulatoryDocument
    from src.models.impact import ImpactAlert, ImpactItem, Severity

    doc = RegulatoryDocument(source="CNBV", external_id="CNBV-USERS-1", title="Circular 9/2026",
                             publication_date=datetime(2026, 12, 1, tzinfo=timezone.utc), raw_text="x")
    session.add(doc)
    await session.flush()
    change = RegulatoryChange(document_id=doc.id, article_ref="artículo 1",
                              change_type=ChangeType.limit_modification, summary="20% → 15%")
    alert = ImpactAlert(document_id=doc.id, title="Circular 9/2026")
    session.add_all([change, alert])
    await session.flush()
    item = ImpactItem(alert_id=alert.id, change_id=change.id, impact_type="contract",
                      affected_name="Loan Agreement", severity=Severity.high, suggestion="Lower the limit")
    session.add(item)
    await session.commit()
    return alert.id, item.id


async def test_bootstrap_personal_keys_and_signed_review(client, session, no_service_keys):
    # Development: no keys, no users → admin, and the UI is told auth is off
    me = (await client.get(f"{API}/users/me")).json()
    assert me["kind"] == "dev" and me["auth_enabled"] is False

    # The first user must be an admin
    bad = await client.post(f"{API}/users/", json={"name": "Ana", "email": "ana@example.com",
                                                    "role": "analyst"})
    assert bad.status_code == 400

    res = await client.post(f"{API}/users/", json={"name": "Ana Pérez", "email": "Ana@Example.com",
                                                    "role": "admin"})
    assert res.status_code == 201
    admin = res.json()
    admin_key = admin["api_key"]
    assert admin["email"] == "ana@example.com" and admin_key.startswith("rca_")
    assert admin["key_prefix"] == admin_key[:12]
    a = {"X-API-Key": admin_key}

    # Auth is now on
    assert (await client.get(f"{API}/dashboard/stats")).status_code == 401
    me = (await client.get(f"{API}/users/me", headers=a)).json()
    assert me == {"name": "Ana Pérez", "email": "ana@example.com", "role": "admin",
                  "kind": "user", "auth_enabled": True}

    # The key itself is never stored
    from sqlalchemy import text
    stored = (await session.execute(text("SELECT key_digest FROM users"))).scalar_one()
    assert admin_key not in stored and len(stored) == 64

    officer = (await client.post(f"{API}/users/", headers=a, json={
        "name": "Luis Gómez", "email": "luis@example.com", "role": "compliance_officer"})).json()
    viewer = (await client.post(f"{API}/users/", headers=a, json={
        "name": "Eva Ruiz", "email": "eva@example.com", "role": "viewer"})).json()
    dup = await client.post(f"{API}/users/", headers=a, json={
        "name": "Other", "email": "LUIS@example.com", "role": "viewer"})
    assert dup.status_code == 409

    v = {"X-API-Key": viewer["api_key"]}
    assert (await client.get(f"{API}/users/", headers=v)).status_code == 403
    assert (await client.get(f"{API}/dashboard/stats", headers=v)).status_code == 200

    # A review is signed by the person whose key made it
    alert_id, item_id = await _alert_with_item(session)
    o = {"X-API-Key": officer["api_key"]}
    assert (await client.post(f"{API}/alerts/{alert_id}/items/{item_id}/review", headers=v,
                              json={"status": "approved"})).status_code == 403
    ok = await client.post(f"{API}/alerts/{alert_id}/items/{item_id}/review", headers=o,
                           json={"status": "modified", "reviewer_notes": "15% from Q2"})
    assert ok.status_code == 200

    item = (await client.get(f"{API}/alerts/{alert_id}", headers=o)).json()["items"][0]
    assert item["reviewed_by"] == "Luis Gómez" and item["approval_status"] == "modified"
    entries = (await client.get(f"{API}/audit/?entity_type=ImpactItem", headers=o)).json()
    assert [(e["actor"], e["action"]) for e in entries] == [("luis@example.com", "item_modified")]
    created = (await client.get(f"{API}/audit/?entity_type=User", headers=o)).json()
    assert {e["actor"] for e in created} == {"dev", "ana@example.com"}

    xlsx = await client.get(f"{API}/export/alerts/{alert_id}.xlsx", headers=o)
    from openpyxl import load_workbook
    rows = list(load_workbook(io.BytesIO(xlsx.content))["Impact Items"].values)
    assert rows[1][rows[0].index("Reviewed By")] == "Luis Gómez"

    # Renaming later does not rewrite who decided
    await client.patch(f"{API}/users/{officer['id']}", headers=a, json={"name": "Luis G. Gómez"})
    item = (await client.get(f"{API}/alerts/{alert_id}", headers=o)).json()["items"][0]
    assert item["reviewed_by"] == "Luis Gómez"


async def test_rotation_deactivation_and_self_protection(client, session, no_service_keys):
    admin = (await client.post(f"{API}/users/", json={"name": "Ana", "email": "ana@example.com",
                                                       "role": "admin"})).json()
    a = {"X-API-Key": admin["api_key"]}
    officer = (await client.post(f"{API}/users/", headers=a, json={
        "name": "Luis", "email": "luis@example.com", "role": "compliance_officer"})).json()

    rotated = (await client.post(f"{API}/users/{officer['id']}/rotate-key", headers=a)).json()
    assert rotated["api_key"] != officer["api_key"]
    assert (await client.get(f"{API}/users/me", headers={"X-API-Key": officer["api_key"]})).status_code == 403
    new = {"X-API-Key": rotated["api_key"]}
    assert (await client.get(f"{API}/users/me", headers=new)).status_code == 200

    off = await client.patch(f"{API}/users/{officer['id']}", headers=a, json={"is_active": False})
    assert off.status_code == 200 and off.json()["is_active"] is False
    assert (await client.get(f"{API}/users/me", headers=new)).status_code == 403

    # An admin cannot lock themselves out
    assert (await client.patch(f"{API}/users/{admin['id']}", headers=a,
                               json={"is_active": False})).status_code == 400
    assert (await client.patch(f"{API}/users/{admin['id']}", headers=a,
                               json={"role": "viewer"})).status_code == 400
    assert (await client.patch(f"{API}/users/{admin['id']}", headers=a,
                               json={"extra": 1})).status_code == 422

    actions = [e["action"] for e in (await client.get(f"{API}/audit/?entity_type=User", headers=a)).json()]
    assert sorted(actions) == ["user_created", "user_created", "user_key_rotated", "user_updated"]


async def test_service_keys_cannot_sign_reviews(client, session, monkeypatch):
    from src.auth import dependencies
    from src.config import settings

    monkeypatch.setattr(settings, "api_keys", '{"k-officer": "compliance_officer"}')
    dependencies._key_map.cache_clear()
    try:
        alert_id, item_id = await _alert_with_item(session)
        s = {"X-API-Key": "k-officer"}
        res = await client.post(f"{API}/alerts/{alert_id}/items/{item_id}/review", headers=s,
                                json={"status": "approved"})
        assert res.status_code == 403 and "personal API key" in res.json()["detail"]
        # …but they still work for everything else their role allows
        assert (await client.get(f"{API}/export/alerts/{alert_id}.xlsx", headers=s)).status_code == 200
        me = (await client.get(f"{API}/users/me", headers=s)).json()
        assert me["kind"] == "service" and me["auth_enabled"] is True
    finally:
        dependencies._key_map.cache_clear()
