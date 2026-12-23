"""ADR-002 against a real database: action on approval, proposed due date, four-eyes closure, reminders."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.integration

API = "/api/v1"
TRANSITORIOS = (
    "Primero.- El presente Decreto entrará en vigor el día siguiente al de su publicación en el Diario Oficial.\n"
    "Segundo.- Las sociedades deberán ajustar sus sistemas a más tardar a los 18 meses siguientes a la fecha de "
    "entrada en vigor del presente Decreto.")


@pytest.fixture
def no_service_keys(monkeypatch, tmp_path):
    from src.auth import dependencies
    from src.config import settings

    monkeypatch.setattr(settings, "api_keys", "{}")
    monkeypatch.setattr(settings, "evidence_dir", tmp_path)
    dependencies._key_map.cache_clear()
    yield
    dependencies._key_map.cache_clear()


async def _users(client):
    admin = (await client.post(f"{API}/users/", json={"name": "Ana Admin", "email": "ana@example.com",
                                                      "role": "admin"})).json()
    a = {"X-API-Key": admin["api_key"]}
    out = {}
    for name, email, role in [("Luis Oficial", "luis@example.com", "compliance_officer"),
                              ("Eva Analista", "eva@example.com", "analyst"),
                              ("Raúl Revisor", "raul@example.com", "analyst")]:
        u = (await client.post(f"{API}/users/", headers=a, json={"name": name, "email": email, "role": role})).json()
        out[name.split()[0].lower()] = ({"X-API-Key": u["api_key"]}, u["id"])
    return out


async def _items(session, n=2):
    from src.models.document import ChangeType, RegulatoryChange, RegulatoryDocument
    from src.models.impact import ImpactAlert, ImpactItem, Severity

    doc = RegulatoryDocument(source="DOF", external_id="DOF-REM-1", title="Reforma LGOAAC", raw_text="x",
                             transitory_text=TRANSITORIOS,
                             publication_date=datetime(2024, 3, 26, tzinfo=timezone.utc))
    session.add(doc)
    await session.flush()
    change = RegulatoryChange(document_id=doc.id, article_ref="artículo 22", summary="certificados electrónicos",
                              change_type=ChangeType.new_requirement)
    alert = ImpactAlert(document_id=doc.id, title="Reforma LGOAAC")
    session.add_all([change, alert])
    await session.flush()
    items = [ImpactItem(alert_id=alert.id, change_id=change.id, impact_type="process",
                        affected_name=f"Proceso {i}", severity=Severity.high, suggestion=f"Ajustar el proceso {i}")
             for i in range(n)]
    session.add_all(items)
    await session.commit()
    return alert.id, [i.id for i in items]


async def test_remediation_flow(client, session, no_service_keys):
    from src.models.audit import AuditLog
    from src.services import remediation_service

    u = await _users(client)
    luis, eva, raul = u["luis"][0], u["eva"][0], u["raúl"][0]
    alert_id, (item1, item2) = await _items(session)

    # Rejecting needs a reason; approving creates one action with the due date proposed from the transitorios
    r = await client.post(f"{API}/alerts/{alert_id}/items/{item2}/review", headers=luis, json={"status": "rejected"})
    assert r.status_code == 422
    r = await client.post(f"{API}/alerts/{alert_id}/items/{item1}/review", headers=luis, json={"status": "approved"})
    assert r.status_code == 200 and r.json()["action_id"]
    aid = r.json()["action_id"]
    a = (await client.get(f"{API}/actions/{aid}", headers=eva)).json()
    assert a["due_date"] == "2025-09-27" and a["due_date_source"] == "transitory"
    assert "18 meses" in a["due_date_quote"] and a["due_date_confirmed"] is False
    assert a["department"] == "Compliance" and a["status"] == "open"

    # Approving again does not duplicate it; backfill finds nothing to do
    await client.post(f"{API}/alerts/{alert_id}/items/{item1}/review", headers=luis, json={"status": "modified",
                                                                                       "reviewer_notes": "ok"})
    assert (await client.get(f"{API}/actions/", headers=eva)).json()["total"] == 1
    assert (await client.post(f"{API}/actions/backfill", headers=eva)).json() == {"created": 0}

    # Owner and confirmation; a confirmed date is extended only by an officer with a rationale
    r = await client.patch(f"{API}/actions/{aid}", headers=eva, json={"owner_id": u["eva"][1], "confirm_due_date": True})
    assert r.status_code == 200 and r.json()["owner"] == "Eva Analista" and r.json()["due_date_confirmed_by"] == "Eva Analista"
    assert (await client.patch(f"{API}/actions/{aid}", headers=eva, json={"due_date": "2025-12-31"})).status_code == 422
    assert (await client.patch(f"{API}/actions/{aid}", headers=luis, json={"due_date": "2025-12-31"})).status_code == 422
    r = await client.patch(f"{API}/actions/{aid}", headers=luis,
                           json={"due_date": "2025-12-31", "rationale": "Proveedor entrega en diciembre."})
    assert r.status_code == 200 and r.json()["due_date"] == "2025-12-31"

    # Split
    parts = (await client.post(f"{API}/actions/{aid}/split", headers=eva,
                               json={"titles": ["Ajustar sistema", "Capacitar personal"]})).json()
    assert [p["title"] for p in parts] == ["Ajustar sistema", "Capacitar personal"]
    second = parts[1]["id"]

    # Implemented needs evidence; only accepted file types
    r = await client.post(f"{API}/actions/{aid}/status", headers=eva, json={"status": "implemented"})
    assert r.status_code == 422 and "evidence" in r.json()["detail"]
    bad = await client.post(f"{API}/actions/{aid}/evidence", headers=eva, files={"file": ("x.exe", b"MZ")})
    assert bad.status_code == 422
    r = await client.post(f"{API}/actions/{aid}/evidence", headers=eva, data={"note": "minuta"},
                          files={"file": ("../../minuta.txt", b"Sistema ajustado", "text/plain")})
    assert r.status_code == 201 and r.json()["evidence"][0]["filename"] == "minuta.txt"
    ev = r.json()["evidence"][0]
    dl = await client.get(f"{API}/actions/{aid}/evidence/{ev['id']}", headers=raul)
    assert dl.status_code == 200 and dl.content == b"Sistema ajustado"
    assert (await client.post(f"{API}/actions/{aid}/status", headers=eva,
                              json={"status": "implemented"})).status_code == 200

    # Four eyes: the owner/implementer cannot verify; another person can; verified is final
    r = await client.post(f"{API}/actions/{aid}/status", headers=eva, json={"status": "verified"})
    assert r.status_code == 422 and "four-eyes" in r.json()["detail"]
    r = await client.post(f"{API}/actions/{aid}/status", headers=raul, json={"status": "verified"})
    assert r.status_code == 200 and r.json()["verified_by"] == "Raúl Revisor"
    assert (await client.post(f"{API}/actions/{aid}/status", headers=luis,
                              json={"status": "cancelled", "note": "ya no aplica nada"})).status_code == 422

    # Cancelling: officer only, with a rationale
    assert (await client.post(f"{API}/actions/{second}/status", headers=eva,
                              json={"status": "cancelled", "note": "Cubierto por otra acción"})).status_code == 422
    assert (await client.post(f"{API}/actions/{second}/status", headers=luis,
                              json={"status": "cancelled"})).status_code == 422
    assert (await client.post(f"{API}/actions/{second}/status", headers=luis,
                              json={"status": "cancelled", "note": "Cubierto por otra acción"})).status_code == 200

    # Reminders: an overdue action and one due soon are flagged once, and audited
    r = await client.post(f"{API}/alerts/{alert_id}/items/{item2}/review", headers=luis,
                          json={"status": "approved", "reviewer_notes": "reconsiderado"})
    third = r.json()["action_id"]
    today = date.today()
    await client.patch(f"{API}/actions/{third}", headers=eva, json={"due_date": str(today - timedelta(days=1))})
    counts = await remediation_service.flag_due(session, today)
    await session.commit()
    assert counts["overdue"] == 1 and counts["newly_flagged"] == 1
    assert (await remediation_service.flag_due(session, today))["newly_flagged"] == 0
    stats = (await client.get(f"{API}/actions/stats", headers=eva)).json()
    assert stats["overdue_by_department"] == {"Compliance": 1}
    assert stats["verified_with_evidence_share"] == 1.0 and stats["by_status"]["verified"] == 1
    dash = (await client.get(f"{API}/dashboard/stats", headers=eva)).json()
    assert dash["actions"]["overdue"] == 1 and dash["actions"]["awaiting_verification"] == 0
    cal = (await client.get(f"{API}/actions/calendar", headers=eva)).json()
    assert [c["id"] for c in cal] == [third] and cal[0]["flag"] == "overdue"

    # Board export: compliance officer only
    assert (await client.get(f"{API}/actions/export", headers=eva)).status_code == 403
    x = await client.get(f"{API}/actions/export?format=xlsx", headers=luis)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    p = await client.get(f"{API}/actions/export?format=pdf", headers=luis)
    assert p.status_code == 200 and p.content[:4] == b"%PDF"

    # No task manager configured: push refused, sync skipped
    assert (await client.post(f"{API}/actions/{third}/push", headers=eva)).status_code == 400
    assert "skipped" in (await client.post(f"{API}/actions/sync", headers=eva)).json()

    session.expire_all()
    actions = {r.action for r in (await session.execute(select(AuditLog))).scalars()}
    for expected in ("action_created", "action_updated", "action_due_date_extended", "action_split",
                     "action_evidence_added", "action_implemented", "action_verified", "action_cancelled",
                     "action_overdue"):
        assert expected in actions, expected
