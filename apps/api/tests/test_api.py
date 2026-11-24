"""End-to-end API tests against the real database (wipes and reseeds a test ceremony).

Run inside Docker:  docker compose run --rm api pytest
"""
import asyncio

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
