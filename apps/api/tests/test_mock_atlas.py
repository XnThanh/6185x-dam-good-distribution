from fastapi.testclient import TestClient

from tickets.mock_atlas import app, ticket_requests


def setup_function():
    ticket_requests.clear()


def test_get_and_post_ticket_request():
    with TestClient(app) as client:
        initial = client.get(
            "/atlas/request-ticket",
            headers={"X-Dev-User": "s0001"},
        )
        assert initial.status_code == 200
        assert initial.json()["requested"] == 4
        assert initial.json()["version"] == 0

        submitted = client.post(
            "/atlas/request-ticket",
            json={"user_id": "s0001", "requested": 7},
        )
        assert submitted.status_code == 200
        assert submitted.json()["requested"] == 7
        assert submitted.json()["assigned"] == 4
        assert submitted.json()["version"] == 1

        fetched = client.get("/atlas/request-ticket", params={"user_id": "900000001"})
        assert fetched.status_code == 200
        assert fetched.json()["requested"] == 7


def test_ticket_request_requires_user_id():
    with TestClient(app) as client:
        response = client.get("/atlas/request-ticket")
        assert response.status_code == 422
