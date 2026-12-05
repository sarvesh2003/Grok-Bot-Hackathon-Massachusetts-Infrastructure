from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.contracts import ReviewStatus, SourceType
from app.data import data_dir, get_evidence_records
from app.evidence.conflicts import find_conflicts

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


@pytest.fixture(autouse=True)
def app_db(tmp_path, monkeypatch):
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))


def test_attribute_system_examples() -> None:
    from app.evidence.signals import attribute_system

    assert attribute_system("Uneven heat on floor 2; boiler running normally") == "Heating distribution (piping, radiators)"
    assert attribute_system("No heat building-wide - boiler down") == "Boiler / heating plant"
    assert attribute_system("Toilet clogged in the boiler room") == "Toilets & plumbing fixtures"
    assert attribute_system("Steam trap failed, rooms 3-5 cold") == "Heating distribution (piping, radiators)"
    assert attribute_system("A consultant noted roof leaks at X") == "Roof"


def test_district_wide_conflicts_are_exactly_techboston_and_bla() -> None:
    found = find_conflicts()
    assert {(item.building_id, item.system, item.status) for item in found} == {
        ("BPS-124", "Boiler / heating plant", ReviewStatus.PROPOSED),
        ("BPS-049", "Roof", ReviewStatus.ESCALATED),
    }
    assert [item.model_dump(mode="json") for item in find_conflicts()] == [item.model_dump(mode="json") for item in found]
    assert not any(item.building_id == "BPS-123" for item in found)
    assert all(item.status in (ReviewStatus.PROPOSED, ReviewStatus.ESCALATED) for item in found)


def test_techboston_proposal_content_and_evidence() -> None:
    proposal = next(item for item in find_conflicts("BPS-124") if item.building_id == "BPS-124")
    assert proposal.original == "2"
    assert proposal.proposed_condition == 5
    assert proposal.proposed == "5"
    assert proposal.proposed_cost_line.value == "replacement"
    assert proposal.status is ReviewStatus.PROPOSED

    records = {record.id: record for record in get_evidence_records("BPS-124", "Boiler / heating plant")}
    assert set(proposal.evidence_ids) == set(records)
    system_table = records["ev-bps-124-boiler-heating-plant-system-table"]
    work_orders = records["ev-bps-124-boiler-heating-plant-work-orders"]
    buildbps = records["ev-bps-124-boiler-heating-plant-buildbps-2015"]
    assert system_table.value == "2"
    assert work_orders.value == "171"
    assert buildbps.value == "Moderate"
    assert "155 tickets across 4 patterns" in proposal.reason
    assert "171 tickets" in proposal.reason
    assert proposal.uncertainty == (
        "Tickets are a signal, not an engineering rating; staff should confirm with an inspection "
        "before the plan relies on this."
    )


def test_bla_assessment_conflict_cites_pdf_and_minutes() -> None:
    proposal = next(item for item in find_conflicts("BPS-049") if item.building_id == "BPS-049")
    assert proposal.status is ReviewStatus.ESCALATED
    assert proposal.original == "2"
    assert proposal.proposed_condition == 4
    assert proposal.proposed == "4"
    assert proposal.proposed_cost_line is None
    assert "ev-bps-049-roof-consultant-pdf-rating-numeric-1-5" in proposal.evidence_ids
    assert "ev-bps-049-roof-consultant-pdf-install-or-last-replaced" in proposal.evidence_ids
    assert any("-minutes-" in evidence_id for evidence_id in proposal.evidence_ids)
    assert "1998" in proposal.reason and "2016" in proposal.reason
    assert proposal.reason.endswith("The system does not pick one; staff must confirm which is current.")
    assert "unknown" in proposal.uncertainty


def test_roof_work_order_evidence_excludes_radiator_and_sink_leaks() -> None:
    roof = next(
        record
        for record in get_evidence_records("BPS-049", "Roof")
        if record.source_type is SourceType.WORK_ORDER
    )
    excerpt = roof.excerpt or ""
    assert "Radiator leaking" not in excerpt
    assert "Sink leaking" not in excerpt


def test_conflicts_route_sync_review_and_resync() -> None:
    client = TestClient(app)
    response = client.get("/api/conflicts", params={"building_id": "BPS-124"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    proposal = body[0]
    assert proposal["building_id"] == "BPS-124" and proposal["status"] == "proposed"

    again = client.get("/api/conflicts", params={"building_id": "BPS-124"}).json()
    assert [item["id"] for item in again] == [proposal["id"]]

    review = client.post(
        f"/api/overrides/{proposal['id']}/review",
        json={"status": "accepted", "reviewer": "Dana Lee", "review_reason": "Outage history matches; inspect."},
    )
    assert review.status_code == 200, review.text
    assert client.get("/api/conflicts", params={"building_id": "BPS-124"}).json() == []

    district = client.get("/api/conflicts")
    assert district.status_code == 200, district.text
    assert any(item["building_id"] == "BPS-049" and item["status"] == "escalated" for item in district.json())
    assert not any(item["id"] == proposal["id"] for item in district.json())


def test_evidence_route_includes_consultant_pdf_records() -> None:
    client = TestClient(app)
    response = client.get("/api/evidence", params={"building_id": "BPS-049", "system": "Roof"})
    assert response.status_code == 200, response.text
    body = response.json()
    consultant = [item for item in body if item["source_type"] == "consultant_pdf"]
    assert consultant
    assert any(item["id"] == "ev-bps-049-roof-consultant-pdf-rating-numeric-1-5" for item in consultant)
    assert len({item["id"] for item in body}) == len(body)
