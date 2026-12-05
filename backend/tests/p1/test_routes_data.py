from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.data import data_dir

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)

client = TestClient(app)


def test_buildings_endpoint_returns_compact_profiles() -> None:
    response = client.get("/api/buildings")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 141
    assert body[0]["systems"] == []
    assert body[0]["ticket_signals"] == []
    assert "labels" in body[0]


def test_building_detail_endpoint_returns_systems_and_ticket_signals() -> None:
    response = client.get("/api/buildings/BPS-123")
    assert response.status_code == 200
    body = response.json()
    assert body["building_id"] == "BPS-123"
    assert len(body["systems"]) == 18
    assert len(body["ticket_signals"]) > 0


def test_building_detail_404_for_unknown_id() -> None:
    response = client.get("/api/buildings/BPS-999")
    assert response.status_code == 404
    assert response.json()["detail"]


def test_concerns_endpoint_returns_extracted_quincy_concern() -> None:
    response = client.get("/api/concerns")
    assert response.status_code == 200
    body = response.json()
    quincy = [item for item in body if item["building_id"] == "BPS-123"]
    assert len(quincy) == 1
    assert quincy[0]["times_raised"] == 5


def test_evidence_endpoint_returns_cited_records() -> None:
    response = client.get("/api/evidence", params={"building_id": "BPS-124", "system": "Boiler / heating plant"})
    assert response.status_code == 200
    body = response.json()
    assert any(item["source_type"] == "work_order" and item["value"] == "171" for item in body)
    assert any(item["source_type"] == "buildbps_2015" and item["value"] == "Moderate" for item in body)


def test_evidence_endpoint_unknown_system_is_empty_not_zero() -> None:
    response = client.get("/api/evidence", params={"building_id": "BPS-124", "system": "Not a system"})
    assert response.status_code == 200
    assert response.json() == []
