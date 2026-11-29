"""Exercise the real chat resolver HTTP route without app startup/settings/live services."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from myrag.api.routers.chat import router


@pytest.fixture
def resolver_client():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.mark.parametrize(
    "field,value",
    [
        ("page_start", "five"),
        ("page_start", []),
        ("page_start", {}),
        ("page_end", "five"),
        ("row_index", "row-two"),
        ("row_index", []),
        ("page_start", True),
        ("page_start", 5.8),
    ],
)
def test_resolver_rejects_malformed_location_without_500(resolver_client, field, value):
    is_row = field == "row_index"
    citation = {
        "title": "inventory.xlsx" if is_row else "manual.pdf",
        "file_id": "f1",
        "source_type": "tabular" if is_row else "chunk",
        "sheet_name": "Data",
        "row_index": 2,
        "page_start": 5,
        "page_end": 5,
    }
    citation[field] = value
    label = "inventory.xlsx | Sheet Data, Row 2" if is_row else "manual.pdf | Page 5"
    response = resolver_client.post(
        "/api/chat/resolve-citation",
        json={"label": label, "citations": [citation]},
    )
    assert response.status_code < 500, response.text
    if response.status_code < 400:
        body = response.json()
        assert body["state"] == "invalid"
        assert body["indices"] == []
        assert body["primary_index"] is None
        assert body["reason"]
    else:
        assert 400 <= response.status_code < 500


@pytest.mark.parametrize("citations", ["not-a-list", ["not-an-object"], [None]])
def test_resolver_validates_evidence_container_type(resolver_client, citations):
    response = resolver_client.post(
        "/api/chat/resolve-citation",
        json={"label": "Page 5", "citations": citations},
    )
    assert 400 <= response.status_code < 500


def test_resolver_valid_http_payload_is_still_resolved(resolver_client):
    response = resolver_client.post(
        "/api/chat/resolve-citation",
        json={
            "label": "Page 5",
            "citations": [
                {
                    "title": "manual.pdf",
                    "file_id": "f1",
                    "page_start": 5,
                    "page_end": 5,
                }
            ],
        },
    )
    assert response.status_code == 200
    assert response.json()["state"] == "resolved"
    assert response.json()["indices"] == [0]
