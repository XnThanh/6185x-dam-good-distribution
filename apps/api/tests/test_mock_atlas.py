"""Mock Atlas -> our API -> database, end to end (needs the database, like test_api.py).

Run inside Docker:  docker compose run --rm api pytest
"""
import asyncio
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from tickets import cli, mock_atlas, services
from globals import BASELINE_TICKETS, TIM_BEAVER, TIM_BEAVER_REQUESTED
from tickets.main import app as api_app
from tickets.settings import settings

SLUG = "test-atlas"


@pytest.fixture(scope="module")
def api_url():
    """Run our API as a real server on a free port, like the api container."""
    asyncio.run(cli.migrate())
    asyncio.run(cli.seed(SLUG, 20, worst_case=False))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(api_app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}"
    original, settings.api_url = settings.api_url, url     # mock Atlas forwards here
    yield url
    settings.api_url = original
    server.should_exit = True
    thread.join()
    asyncio.run(_close(SLUG))


@pytest.fixture(scope="module")
def atlas(api_url):
    with TestClient(mock_atlas.app) as client:
        yield client


async def _close(slug):
    async with await services.connect() as conn:
        await conn.execute("UPDATE ceremonies SET status = 'closed' WHERE slug = %s", (slug,))
        await conn.commit()


def test_submission_reaches_our_database(atlas):
    # Student 900000005 is seeded; resubmitting the degree application updates our DB.
    sent = atlas.post("/atlas/request-ticket",
                      json={"student_id": "900000005", "requested": 7, "ceremony": SLUG})
    assert sent.status_code == 200
    assert sent.json()["requested"] == 7

    # Reading back through Atlas (query param or header) shows the same database row.
    by_param = atlas.get("/atlas/request-ticket", params={"student_id": "900000005", "ceremony": SLUG})
    by_header = atlas.get("/atlas/request-ticket", params={"ceremony": SLUG},
                          headers={"X-Dev-Student-Id": "900000005"})
    assert by_param.json()["requested"] == by_header.json()["requested"] == 7


def test_new_student_is_created_with_baseline(atlas):
    # Student 900000500 was never seeded: their first submission creates them.
    first = atlas.post("/atlas/request-ticket",
                       json={"student_id": "900000500", "requested": 6, "ceremony": SLUG})
    assert first.status_code == 200
    assert first.json()["requested"] == 6
    assert first.json()["assigned"] == BASELINE_TICKETS   # extras come from a round
    assert first.json()["status"] == "pending"


def test_allocation_round_sees_atlas_submissions(atlas):
    atlas.post("/atlas/request-ticket", json={"student_id": "900000001", "requested": 1, "ceremony": SLUG})
    atlas.post("/atlas/request-ticket", json={"student_id": "900000002", "requested": 5, "ceremony": SLUG})

    async def run():
        async with await services.connect() as conn:
            return await services.run_allocation(conn, SLUG)
    result = asyncio.run(run())
    assert result["pool_before"] > 0

    after = atlas.get("/atlas/request-ticket", params={"student_id": "900000002", "ceremony": SLUG}).json()
    assert after["assigned"] >= BASELINE_TICKETS


def test_errors_pass_through(atlas):
    missing = atlas.get("/atlas/request-ticket", params={"ceremony": SLUG})
    assert missing.status_code == 422
    unknown_ceremony = atlas.post("/atlas/request-ticket",
                                  json={"student_id": "900000001", "requested": 4, "ceremony": "nope"})
    assert unknown_ceremony.status_code == 404


def test_kerberos_is_not_an_identifier(atlas):
    assert atlas.get("/atlas/s0001").status_code == 404
    assert atlas.get("/atlas/900000001").json()["student_kerb"] == "s0001"


def test_tim_beaver_is_the_demo_student(atlas):
    # The mock UI logs in as 900000000: Atlas knows him by name, and seed fixes his request.
    assert atlas.get("/atlas/900000000").json() == TIM_BEAVER
    assert atlas.get("/atlas/timbeaver").status_code == 404           # kerb is not an identifier
    mine = atlas.get("/atlas/request-ticket", params={"student_id": "900000000", "ceremony": SLUG}).json()
    assert mine["requested"] == TIM_BEAVER_REQUESTED
    assert mine["assigned"] == min(TIM_BEAVER_REQUESTED, BASELINE_TICKETS)


def test_internal_routes_need_the_service_token(api_url):
    r = httpx.put(f"{api_url}/internal/v1/ceremonies/{SLUG}/requests/900000001",
                  json={"student": mock_atlas.resolve_student("900000001"), "requested": BASELINE_TICKETS},
                  headers={"X-Service-Token": "wrong"})
    assert r.status_code == 401
