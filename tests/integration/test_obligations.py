"""ADR-003 against a real database: extraction (fake model), confirmation, controls, lineage, reports."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from tests.test_obligations import sentence_echo_client

pytestmark = pytest.mark.integration

API = "/api/v1"
TITLE = "Ley de Instituciones de Crédito — texto vigente, última reforma DOF {}"
V1 = ("Artículo 2.- Las instituciones deberán mantener un sistema de control interno documentado.\n"
      "Artículo 48 Bis 1.- Las instituciones deberán proporcionar al Banco de México la información que al efecto "
      "requiera. La Comisión podrá solicitar documentos. Queda prohibido a las instituciones destruir los billetes "
      "presuntamente falsos.\n")
V2 = V1.replace("la información que al efecto requiera", "la información que al efecto requiera, en un plazo de diez días")


@pytest.fixture
def fake_model(monkeypatch):
    from src.auth import dependencies
    from src.config import settings
    from src.services import llm

    monkeypatch.setattr(settings, "api_keys", "{}")
    monkeypatch.setattr(settings, "llm_provider", "ollama")      # llm_enabled, never a real call:
    monkeypatch.setattr(llm, "get_client", sentence_echo_client)  # the fake answers from the sentence
    dependencies._key_map.cache_clear()
    yield
    dependencies._key_map.cache_clear()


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


async def _doc(session, ext, title, text, *, baseline=False, changed=(), transitory=None):
    from src.models.document import ChangeType, RegulatoryChange, RegulatoryDocument

    doc = RegulatoryDocument(source="DOF", external_id=ext, title=title, raw_text=text, is_baseline=baseline,
                             transitory_text=transitory, publication_date=datetime(2026, 1, 15, tzinfo=timezone.utc))
    session.add(doc)
    await session.flush()
    for art in changed:
        session.add(RegulatoryChange(document_id=doc.id, article_ref=art, summary="cambio",
                                     change_type=ChangeType.limit_modification))
    await session.commit()
    return doc.id


async def test_register_flow(client, session, fake_model):
    from src.models.audit import AuditLog

    luis, eva = await _users(client)
    v1 = await _doc(session, "MX-LEY-LIC-20240101", TITLE.format("01-01-2024"), V1, baseline=True)

    # Extraction: 3 deontic sentences (the "podrá" is a power, not a candidate), all proposed
    r = await client.post(f"{API}/obligations/extract/{v1}", headers=eva, json={})
    assert r.status_code == 202 and r.json()["candidates"] == 3
    runs = (await client.get(f"{API}/obligations/runs?document_id={v1}", headers=eva)).json()
    assert runs[0]["status"] == "done" and runs[0]["structured"] == 3 and runs[0]["discarded"] == 0
    proposed = (await client.get(f"{API}/obligations/?status=proposed", headers=eva)).json()["items"]
    assert len(proposed) == 3
    assert all(p["span"] in p["sentence"] for p in proposed)
    by_kind = {(p["article_key"], p["kind"]): p for p in proposed}
    duty = by_kind[("artículo 48 bis 1", "obligation")]
    ban = by_kind[("artículo 48 bis 1", "prohibition")]
    art2 = by_kind[("artículo 2", "obligation")]

    # Re-running does not duplicate proposals
    await client.post(f"{API}/obligations/extract/{v1}", headers=eva, json={})
    assert (await client.get(f"{API}/obligations/?status=proposed", headers=eva)).json()["total"] == 3

    # Review: reject needs a reason; confirm can edit the paraphrase, never the span
    assert (await client.post(f"{API}/obligations/{ban['id']}/reject", headers=eva, json={"reason": "x"})).status_code == 422
    assert (await client.post(f"{API}/obligations/{ban['id']}/reject", headers=eva,
                              json={"reason": "Duplica una regla interna"})).json()["status"] == "rejected"
    r = await client.post(f"{API}/obligations/{duty['id']}/confirm", headers=eva,
                          json={"subject": "Instituciones de crédito", "note": "revisado"})
    assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["edited"] is True
    assert r.json()["reviewed_by"] == "Eva Analista" and r.json()["span"] == duty["span"]
    assert (await client.post(f"{API}/obligations/{art2['id']}/confirm", headers=eva, json={})).status_code == 200
    assert (await client.post(f"{API}/obligations/{art2['id']}/confirm", headers=eva, json={})).status_code == 422

    # Controls: one by hand, two by CSV import (upsert by external_id)
    c1 = (await client.post(f"{API}/obligations/controls", headers=eva, json={
        "name": "Reporte a Banxico", "owner": "Tesorería", "department": "Treasury", "frequency": "mensual"})).json()
    csv = "external_id;name;owner;department\nC-01;Control interno;Contraloría;Compliance\nC-02;Bóveda;Operaciones;Risk\n"
    r = await client.post(f"{API}/obligations/controls/import", headers=eva,
                          files={"file": ("controles.csv", csv.encode("utf-8"), "text/csv")})
    assert r.json() == {"rows": 2, "created": 2, "updated": 0}
    r = await client.post(f"{API}/obligations/controls/import", headers=eva,
                          files={"file": ("controles.csv", csv.replace("Bóveda", "Bóveda central").encode(), "text/csv")})
    assert r.json()["updated"] == 2
    assert (await client.post(f"{API}/obligations/controls/import", headers=eva,
                              files={"file": ("x.pdf", b"%PDF", "application/pdf")})).status_code == 422

    # Links: only to active obligations
    assert (await client.post(f"{API}/obligations/{ban['id']}/links", headers=eva,
                              json={"kind": "control", "control_id": c1["id"]})).status_code == 422
    r = await client.post(f"{API}/obligations/{duty['id']}/links", headers=eva, json={"kind": "control", "control_id": c1["id"]})
    assert r.status_code == 201 and r.json()["links"][0]["control_name"] == "Reporte a Banxico"
    await client.post(f"{API}/obligations/{duty['id']}/links", headers=eva, json={"kind": "policy", "reference": "Manual PLD §4"})

    cov = (await client.get(f"{API}/obligations/coverage", headers=eva)).json()
    assert cov["active"] == 2 and cov["with_control"] == 1 and cov["coverage"] == 0.5
    gaps = (await client.get(f"{API}/obligations/?without_control=true", headers=eva)).json()["items"]
    assert [g["id"] for g in gaps] == [art2["id"]]

    assert (await client.get(f"{API}/obligations/export", headers=eva)).status_code == 403
    x = await client.get(f"{API}/obligations/export", headers=luis)
    assert x.status_code == 200 and x.content[:2] == b"PK"

    # Lineage: a reform changes art. 48 Bis 1 → its obligations are superseded, the control flagged,
    # one ADR-002 review action opened with the due date from the transitorios
    v2 = await _doc(session, "MX-LEY-LIC-20260115", TITLE.format("15-01-2026"), V2, changed=["artículo 48 bis 1"],
                    transitory="Primero.- El presente Decreto entrará en vigor el 1o. de marzo de 2026.")
    r = (await client.post(f"{API}/obligations/lineage/{v2}", headers=eva)).json()
    assert r["superseded"] == 1 and r["controls_flagged"] == 1 and r["actions"] == 1
    assert (await client.post(f"{API}/obligations/lineage/{v2}", headers=eva)).json()["actions"] == 0   # idempotent
    controls = (await client.get(f"{API}/obligations/controls?review_only=true", headers=eva)).json()
    assert [c["name"] for c in controls] == ["Reporte a Banxico"] and "48 bis 1" in controls[0]["review_reason"]
    actions = (await client.get(f"{API}/actions/", headers=eva)).json()["items"]
    assert len(actions) == 1 and actions[0]["control_id"] == c1["id"] and actions[0]["impact_item_id"] is None
    assert actions[0]["due_date"] == "2026-01-30" and actions[0]["due_date_source"] == "entry_into_force"
    exposed = (await client.get(f"{API}/obligations/exposure", headers=eva)).json()
    assert [e["control"] for e in exposed] == ["Reporte a Banxico"]

    # Re-extract only the changed article: the new obligation points to the old one; confirming carries links
    r = await client.post(f"{API}/obligations/extract/{v2}", headers=eva, json={"articles": ["artículo 48 bis 1"]})
    assert r.status_code == 202 and r.json()["candidates"] == 2
    new = [p for p in (await client.get(f"{API}/obligations/?status=proposed&document_id={v2}", headers=eva)).json()["items"]
           if p["kind"] == "obligation"][0]
    assert new["previous_id"] == duty["id"]
    r = (await client.post(f"{API}/obligations/{new['id']}/confirm", headers=eva, json={})).json()
    assert sorted(lk["kind"] for lk in r["links"]) == ["control", "policy"] and all(lk["carried"] for lk in r["links"])

    # Closing the control review needs a note
    assert (await client.post(f"{API}/obligations/controls/{c1['id']}/reviewed", headers=eva,
                              json={"note": "corto"})).status_code == 422
    assert (await client.post(f"{API}/obligations/controls/{c1['id']}/reviewed", headers=eva,
                              json={"note": "Plazo de diez días incorporado al procedimiento"})).json()["review_required"] is False

    session.expire_all()
    actions_logged = {a.action for a in (await session.execute(select(AuditLog))).scalars()}
    for expected in ("obligations_extraction_started", "obligations_extraction_finished", "obligation_confirmed",
                     "obligation_rejected", "controls_imported", "obligation_linked", "obligation_superseded",
                     "control_reviewed"):
        assert expected in actions_logged, expected


async def test_extraction_respects_applicability(client, session, fake_model):
    from src.services.applicability_service import save_profile

    officer, analyst = await _users(client)
    await save_profile(session, {"name": "SOFOM", "entity_types": ["sofom"], "jurisdictions": ["MX"],
                                 "licences": [], "products": [], "rule_ids": []},
                       actor="test", user_id=None, name="test")
    await session.commit()
    doc = await _doc(session, "MX-LEY-X", TITLE.format("01-01-2024"), V1, baseline=True)
    r = await client.post(f"{API}/obligations/extract/{doc}", headers=analyst, json={})
    assert r.status_code == 409 and "applicability" in r.json()["detail"]


async def test_no_model_configured(client, session, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    doc = await _doc(session, "MX-LEY-Y", TITLE.format("01-01-2024"), V1, baseline=True)
    r = await client.post(f"{API}/obligations/extract/{doc}", json={})
    assert r.status_code == 422 and "no model configured" in r.json()["detail"]
