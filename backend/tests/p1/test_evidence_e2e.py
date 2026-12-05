"""Generated conflict -> human acceptance -> snapshot -> raw/corrected plans -> compare."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import app
from app.data import data_dir

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


@pytest.fixture(autouse=True)
def app_db(tmp_path, monkeypatch):
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))


def test_generated_techboston_override_produces_scope_change() -> None:
    client = TestClient(app)
    response = client.get("/api/conflicts", params={"building_id": "BPS-124"})
    assert response.status_code == 200, response.text
    proposals = response.json()
    assert len(proposals) == 1
    generated = proposals[0]
    override_id = generated["id"]
    assert generated["status"] == "proposed"

    review = client.post(
        f"/api/overrides/{override_id}/review",
        json={"status": "accepted", "reviewer": "Dana Lee", "review_reason": "Outage history matches; inspect."},
    )
    assert review.status_code == 200, review.text

    snapshot_response = client.post("/api/snapshots", json={"parent_id": "snap-raw", "created_by": "Dana Lee"})
    assert snapshot_response.status_code == 200, snapshot_response.text
    snapshot = snapshot_response.json()
    assert snapshot["accepted_override_ids"] == [override_id]

    plans = {}
    for snapshot_id in ("snap-raw", snapshot["id"]):
        plan_response = client.post(
            "/api/portfolio",
            json={"snapshot_id": snapshot_id, "weights": {"severity": 1}, "budget_usd": 900_000_000},
        )
        assert plan_response.status_code == 200, plan_response.text
        plans[snapshot_id] = plan_response.json()

    compare_response = client.post(
        "/api/compare",
        json={"base_id": plans["snap-raw"]["id"], "alt_id": plans[snapshot["id"]]["id"]},
    )
    assert compare_response.status_code == 200, compare_response.text
    comparison = compare_response.json()
    assert len(comparison["scope_changes"]) == 1
    change = comparison["scope_changes"][0]
    assert change["building_id"] == "BPS-124"
    assert change["system"] == "Boiler / heating plant"
    assert change["delta_line_usd"] == 3_904_000
    assert change["override_id"] == override_id
