from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.contracts import ExistingCommitment
from app.data import CommitmentRow, data_dir, list_commitments

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


def test_commitment_typed_dict_and_contract_stay_in_sync() -> None:
    assert set(CommitmentRow.__annotations__) == set(ExistingCommitment.model_fields)
    rows = [ExistingCommitment(**row) for row in list_commitments()]
    assert len(rows) == 51
    assert all(row.label.value == "PUBLIC" and row.match_label.value == "DERIVED" for row in rows)


def test_commitments_route_returns_all_fy27_rows() -> None:
    response = TestClient(app).get("/api/commitments")
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 51
    assert all(row["fiscal_year"] == "FY27" for row in body)
    assert len({row["id"] for row in body}) == 51


def test_commitments_route_filters_to_madison_park() -> None:
    response = TestClient(app).get("/api/commitments", params={"building_id": "BPS-116"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    row = body[0]
    assert row["project_title"] == "Madison Park Technical Vocational High School Design"
    assert row["total_budget_usd"] == 100_000_000.0
    assert row["building_ids"] == ["BPS-116"]
    assert row["label"] == "PUBLIC"
    assert row["match_label"] == "DERIVED"


def test_data_quality_route_filters_and_includes_district_flags() -> None:
    client = TestClient(app)
    response = client.get("/api/data_quality", params={"building_id": "BPS-123"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body
    assert all(flag["building_id"] == "BPS-123" for flag in body)
    assert any(flag["kind"] == "join" and "BPS-126" in flag["detail"] and "719" in flag["detail"] for flag in body)

    district = client.get("/api/data_quality")
    assert district.status_code == 200, district.text
    district_body = district.json()
    assert len(district_body) == 569
    assert any(flag["building_id"] is None and flag["field"] == "public_schools_buildbps_2015-16" for flag in district_body)
    assert any(flag["building_id"] is None and "White Stadium" in flag["detail"] for flag in district_body)
