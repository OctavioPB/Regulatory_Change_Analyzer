"""ADR-001 against a real database: profile, suggestion on mapping, signed decisions, overrides, gate."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.integration

API = "/api/v1"
PROFILE = {"name": "Financiera Ejemplo, SOFOM ENR", "entity_types": ["sofom"], "jurisdictions": ["MX"],
           "licences": [], "products": ["crédito simple"], "rule_ids": ["R001", "R003", "R004", "R006"]}


@pytest.fixture
def no_service_keys(monkeypatch):
    from src.auth import dependencies
    from src.config import settings

    monkeypatch.setattr(settings, "api_keys", "{}")
    dependencies._key_map.cache_clear()
    yield
    dependencies._key_map.cache_clear()


async def _doc(session, source, ext, title, text):
    from src.models.document import ChangeType, RegulatoryChange, RegulatoryDocument

    doc = RegulatoryDocument(source=source, external_id=ext, title=title, raw_text=text,
                             publication_date=datetime(2026, 12, 1, tzinfo=timezone.utc))
    session.add(doc)
    await session.flush()
    session.add(RegulatoryChange(document_id=doc.id, article_ref="artículo 1", summary=text, new_text=text,
                                 change_type=ChangeType.new_requirement))
    await session.commit()
    return doc.id


async def _users(client):
    admin = (await client.post(f"{API}/users/", json={"name": "Ana Admin", "email": "ana@example.com",
                                                      "role": "admin"})).json()
    a = {"X-API-Key": admin["api_key"]}
    keys = {}
    for name, email, role in [("Luis Oficial", "luis@example.com", "compliance_officer"),
                              ("Eva Analista", "eva@example.com", "analyst")]:
        keys[role] = {"X-API-Key": (await client.post(f"{API}/users/", headers=a, json={
            "name": name, "email": email, "role": role})).json()["api_key"]}
    return keys["compliance_officer"], keys["analyst"]


async def test_no_profile_means_everything_applies(client, session):
    from src.models.applicability import ApplicabilityAssessment, Decision
    from src.services.impact_service import map_all_pending

    await _doc(session, "SEC", "SEC-1", "Rule for advisers", "Investment advisers shall …")
    assert await map_all_pending(session) == 1
    a = (await session.execute(select(ApplicabilityAssessment))).scalar_one()
    assert a.decision == Decision.applies and a.decided_by == "system" and a.profile_version is None


async def test_triage_flow(client, session, no_service_keys):
    from src.models.applicability import ApplicabilityAssessment
    from src.models.audit import AuditLog
    from src.models.impact import ImpactAlert
    from src.services.impact_service import map_all_pending

    officer, analyst = await _users(client)
    assert (await client.post(f"{API}/contracts/seed", headers=analyst)).status_code == 201

    # Only a compliance officer edits the profile; validation refuses unknown values
    assert (await client.put(f"{API}/applicability/profile", headers=analyst, json=PROFILE)).status_code == 403
    bad = await client.put(f"{API}/applicability/profile", headers=officer, json={**PROFILE, "rule_ids": ["R999"]})
    assert bad.status_code == 422
    res = await client.put(f"{API}/applicability/profile", headers=officer, json=PROFILE)
    assert res.status_code == 200 and res.json()["version"] == 1 and res.json()["updated_by"] == "Luis Oficial"

    sec = await _doc(session, "SEC", "SEC-2", "Advisers rule", "Investment advisers shall adopt policies.")
    sofom = await _doc(session, "CNBV", "CNBV-2", "Circular SOFOM",
                       "Las SOFOM deberán reportar cada crédito otorgado.")
    seguros = await _doc(session, "DOF", "DOF-2", "Reforma seguros",
                         "Las instituciones de seguros deberán constituir reservas.")

    # Mapping creates the suggestions and maps nothing: every document waits for a person
    assert await map_all_pending(session) == 0
    await session.commit()
    inbox = (await client.get(f"{API}/applicability/", headers=analyst)).json()
    assert inbox["total"] == 3
    by_doc = {i["document_id"]: i for i in inbox["items"]}
    assert by_doc[str(sec)]["suggestion"] == "not_applicable"
    assert by_doc[str(sofom)]["suggestion"] == "applies"
    assert by_doc[str(seguros)]["suggestion"] == "not_applicable"
    assert all(i["reasons"] for i in inbox["items"])

    # Analyst agrees: no rationale needed; the decision is signed and mapping runs
    sid = by_doc[str(sofom)]["id"]
    res = await client.post(f"{API}/applicability/{sid}/decide", headers=analyst, json={"decision": "applies"})
    assert res.status_code == 200 and res.json()["decided_by"] == "Eva Analista"
    session.expire_all()
    assert (await session.execute(select(ImpactAlert).where(ImpactAlert.document_id == sofom))).first()
    assert (await session.execute(select(ImpactAlert).where(ImpactAlert.document_id == sec))).first() is None

    # Disagreeing with a suggestion needs a rationale; an analyst cannot override a decision
    res = await client.post(f"{API}/applicability/{sid}/decide", headers=analyst,
                            json={"decision": "not_applicable", "rationale": "No aplica a nosotros."})
    assert res.status_code == 422 and "compliance officer" in res.json()["detail"]
    nid = by_doc[str(sec)]["id"]
    res = await client.post(f"{API}/applicability/{nid}/decide", headers=analyst, json={"decision": "applies"})
    assert res.status_code == 422 and "rationale" in res.json()["detail"]

    # Batch: not_applicable for both out-of-scope documents, one rationale, all or nothing
    gid = by_doc[str(seguros)]["id"]
    res = await client.post(f"{API}/applicability/batch", headers=analyst, json={
        "ids": [nid, gid], "decision": "not_applicable", "rationale": "Fuera del perfil: SEC y seguros."})
    assert res.status_code == 200 and res.json() == {"decided": 2, "to_map": 0}

    # The officer reopens one; reopening is audited and puts it back in the inbox
    assert (await client.post(f"{API}/applicability/{gid}/reopen", headers=analyst,
                              json={"rationale": "Revisar otra vez."})).status_code == 403
    res = await client.post(f"{API}/applicability/{gid}/reopen", headers=officer,
                            json={"rationale": "La reforma toca reaseguro de crédito."})
    assert res.status_code == 200 and res.json()["decision"] == "pending"

    # The officer overrides the SEC decision with a rationale
    res = await client.post(f"{API}/applicability/{nid}/decide", headers=officer,
                            json={"decision": "partially_applies", "rationale": "Asesoría de inversión en filial.",
                                  "scope_note": "Solo la filial de asesoría"})
    assert res.status_code == 200 and res.json()["scope_note"] == "Solo la filial de asesoría"

    stats = (await client.get(f"{API}/applicability/stats", headers=analyst)).json()
    assert stats["pending"] == 1 and stats["decided_by_people"] == 2 and stats["override_share"] == 0.5

    # A profile change re-suggests pending assessments only, and bumps the version
    res = await client.put(f"{API}/applicability/profile", headers=officer,
                           json={**PROFILE, "entity_types": ["sofom", "aseguradora"]})
    assert res.json()["version"] == 2
    session.expire_all()
    pending = (await session.execute(select(ApplicabilityAssessment).where(
        ApplicabilityAssessment.document_id == seguros))).scalar_one()
    assert pending.suggestion.value == "applies" and pending.profile_version == 2

    actions = [r.action for r in (await session.execute(
        select(AuditLog).order_by(AuditLog.created_at))).scalars()]
    for expected in ("institution_profile_saved", "applicability_suggested", "applicability_decided",
                     "applicability_reopened", "applicability_overridden"):
        assert expected in actions
