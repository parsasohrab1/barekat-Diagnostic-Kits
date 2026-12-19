"""Regression tests for authentication on sample-management routes."""

from fastapi import HTTPException
from fastapi.testclient import TestClient

from parsel_diagnostics.api.deps import get_current_user
from parsel_diagnostics.api.main import create_app
from parsel_diagnostics.core.database import get_db


def _reject_unauthenticated_request():
    raise HTTPException(status_code=401, detail="Authentication required")


def test_all_sample_management_routes_require_authentication():
    app = create_app()
    app.dependency_overrides[get_current_user] = _reject_unauthenticated_request
    app.dependency_overrides[get_db] = lambda: None

    with TestClient(app) as client:
        responses = [
            client.post("/api/v1/samples/", json={}),
            client.post("/api/v1/samples/upload", data={"sample_id": "SAMPLE-1"}),
            client.get("/api/v1/samples/"),
            client.get("/api/v1/samples/SAMPLE-1"),
            client.post("/api/v1/calibration/", json={}),
            client.post(
                "/api/v1/calibration/upload",
                data={"lot_number": "LOT-1"},
                files={"curve_file": ("curve.json", b"[]", "application/json")},
            ),
            client.get("/api/v1/calibration/LOT-1"),
        ]

    assert [response.status_code for response in responses] == [401] * 7
