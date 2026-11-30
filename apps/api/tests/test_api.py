"""End-to-end API tests against the real database (wipes and reseeds a test ceremony).

Run inside Docker:  docker compose run --rm api pytest
"""
import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient

from tickets import cli, services
from tickets.main import app

SLUG = "test-ceremony"
U = {"X-Dev-Student-Id": "900000003"}


@pytest.fixture(scope="module")
def client():
    asyncio.run(cli.migrate())
    asyncio.run(cli.seed(SLUG, 50, worst_case=True))
    with TestClient(app) as c:
        yield c
    asyncio.run(_close_test_ceremony())   # so nightly rounds ignore it afterwards


async def _close_test_ceremony():
    async with await services.connect() as conn:
        await conn.execute("UPDATE ceremonies SET status = 'closed' WHERE slug = %s", (SLUG,))
        await conn.commit()


def test_full_round_trip(client):
    me = client.get(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U).json()

    # Ask for 8 tickets: stays pending until the next round.
    r = client.put(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U,
                   json={"requested": 8, "version": me["version"]})
    assert r.status_code == 200
    assert r.json()["status"] == "pending"

    # Reusing the old version number is rejected (stale browser tab).
    stale = client.put(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U,
                       json={"requested": 2, "version": me["version"]})
    assert stale.status_code == 409

    # Dry run writes nothing; a real run hands out the released tickets.
    before = client.get(f"/admin/v1/ceremonies/{SLUG}/summary").json()
    assert client.post(f"/admin/v1/ceremonies/{SLUG}/runs", json={"dry_run": True}).json()["dry_run"]
    assert client.get(f"/admin/v1/ceremonies/{SLUG}/summary").json() == before

    run = client.post(f"/admin/v1/ceremonies/{SLUG}/runs", json={}).json()
    after = client.get(f"/admin/v1/ceremonies/{SLUG}/summary").json()
    assert after["assigned"] <= after["capacity"]
    assert run["students_changed"] > 0

    # Lowering a request releases tickets immediately, no round needed.
    cur = client.get(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U).json()
    low = client.put(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U,
                     json={"requested": 2, "version": cur["version"]}).json()
    assert low["assigned"] == 2 and low["status"] == "released"


def test_guest_ticket_qr_codes_match_assigned_tickets(client, monkeypatch):
    monkeypatch.setattr(services, "qr_codes_available", lambda today=None: False)
    request = client.get(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U).json()
    metadata = client.get(f"/api/v1/ceremonies/{SLUG}/my-tickets", headers=U).json()

    assert len(metadata["tickets"]) == request["assigned"]
    assert all("qr_code" not in ticket for ticket in metadata["tickets"])
    assert request["qr_codes_available_on"] == "2027-05-24"

    first = client.get(f"/api/v1/ceremonies/{SLUG}/my-tickets/qr-codes", headers=U)
    second = client.get(f"/api/v1/ceremonies/{SLUG}/my-tickets/qr-codes", headers=U)
    assert first.status_code == second.status_code == 409


def test_guest_ticket_qr_codes_are_returned_by_the_explicit_endpoint(client, monkeypatch):
    monkeypatch.setattr(services, "qr_codes_available", lambda today=None: True)
    request = client.get(f"/api/v1/ceremonies/{SLUG}/my-request", headers=U).json()
    first = client.get(f"/api/v1/ceremonies/{SLUG}/my-tickets/qr-codes", headers=U)
    second = client.get(f"/api/v1/ceremonies/{SLUG}/my-tickets/qr-codes", headers=U)

    assert first.status_code == 200
    tickets = first.json()["tickets"]
    assert len(tickets) == request["assigned"]
    assert [ticket["number"] for ticket in tickets] == list(range(1, len(tickets) + 1))
    assert all(ticket["qr_code"].startswith("data:image/svg+xml;base64,") for ticket in tickets)
    assert len({ticket["qr_code"] for ticket in tickets}) == len(tickets)
    assert second.json() == first.json()

    if request["assigned"] > 0:
        reduced = client.put(
            f"/api/v1/ceremonies/{SLUG}/my-request", headers=U,
            json={"requested": request["assigned"] - 1, "version": request["version"]},
        )
        assert reduced.status_code == 200
        remaining = client.get(
            f"/api/v1/ceremonies/{SLUG}/my-tickets/qr-codes", headers=U,
        ).json()["tickets"]
        assert len(remaining) == reduced.json()["assigned"]


def test_qr_codes_are_available_only_on_the_release_date():
    assert services.qr_codes_available(date(2027, 5, 24))
    assert not services.qr_codes_available(date(2027, 5, 23))
    assert not services.qr_codes_available(date(2027, 5, 25))


def test_concurrent_edits_and_round(client):
    async def scenario():
        async def edit(i: int):
            async with await services.connect() as conn:
                sid = f"9{i:08d}"
                mine = await services.get_my_request(conn, SLUG, sid)
                await services.update_request(conn, SLUG, sid, (i % 9) + 1, mine["version"])

        async def round_():
            async with await services.connect() as conn:
                await services.run_allocation(conn, SLUG)

        await asyncio.gather(*(edit(i) for i in range(10, 50)), round_(), round_())
        async with await services.connect() as conn:
            return await services.summary(conn, SLUG)

    s = asyncio.run(scenario())
    assert s["assigned"] <= s["capacity"]
