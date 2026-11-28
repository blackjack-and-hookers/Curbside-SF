"""Integration checks against the imported DataSF schema, when present."""

import pytest

from app import DB, app


@pytest.mark.skipif(not DB.exists(), reason="requires an imported public snapshot")
def test_published_schema_and_heat_conservation():
    query = {
        "lat": 37.7845298,
        "lon": -122.4209858,
        "window": "custom",
        "custom": 73,
        "tickets": "meter",
        "filter": "total",
    }
    response = app.test_client().get("/api/parking", query_string=query)
    assert response.status_code == 200
    data = response.get_json()
    assert data["street"] and data["rules"]
    assert "here" in data["options"]
    assert data["guide"]["windows"]["custom"] == 73
    tickets = data["tickets"]
    assert sum(cell[2] for cell in tickets["cells"]) == tickets["total"]
    assert sum(sum(row) for row in tickets["week"]) == tickets["total"]
    assert sum(b["count"] for b in tickets["bars"]) == tickets["matched"]
