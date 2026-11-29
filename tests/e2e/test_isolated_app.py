"""Fixture startup and actual API integration can be verified without a browser process."""

from fastapi.testclient import TestClient

from tests.e2e.isolated_app import app


def test_isolated_browser_fixture_serves_real_chat_and_resolver():
    app.state.resolver_unavailable = False
    with TestClient(app) as client:
        assert client.get("/api/fixture-marker").json()["isolated"] is True
        sessions = client.get("/api/chat/sessions").json()
        assert len(sessions) == 1
        sid = sessions[0]["id"]
        messages = client.get(f"/api/chat/sessions/{sid}/messages").json()
        assert len(messages) == 5
        evidence = messages[0]["citations"]
        resolved = client.post(
            "/api/chat/resolve-citation", json={"label": "Trang 5", "citations": evidence}
        )
        assert resolved.json()["state"] == "resolved"
        assert resolved.json()["indices"] == [0]
        response = client.post(
            "/api/chat/stream", json={"session_id": sid, "query": "Count all items in manual.pdf"}
        )
        assert response.status_code == 200
        assert "event: done" in response.text
        saved = client.get(f"/api/chat/sessions/{sid}/messages").json()[-1]
        assert saved["metadata"]["verification"]["coverage"]["total"] == 20
        assert saved["metadata"]["verification"]["status"] == "caution"
        client.post("/api/fixture-resolver-outage")
        assert (
            client.post(
                "/api/chat/resolve-citation", json={"label": "Trang 5", "citations": evidence}
            ).status_code
            == 503
        )
    app.state.resolver_unavailable = False
