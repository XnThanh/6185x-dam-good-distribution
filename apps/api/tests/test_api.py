"""End-to-end API tests against the real database (wipes and reseeds a test ceremony).

Run inside Docker:  docker compose run --rm api pytest
"""
import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient

from globals import BASELINE_TICKETS
from tickets import cli, services
from tickets.main import app

SLUG = "test-ceremony"
U = {"X-Dev-Student-Id": "900000003"}


@pytest.fixture(scope="module")
def client():
    asyncio.run(cli.migrate())
    # Scarce on purpose: 50 students but only 4 seats each, so rounds need the lottery.
    asyncio.run(cli.seed(SLUG, 50, worst_case=True, capacity=50 * BASELINE_TICKETS))
    with TestClient(app) as c:
        yield c
    asyncio.run(_close_test_ceremony(SLUG))   # so nightly rounds ignore it afterwards


async def _close_test_ceremony(slug):
    async with await services.connect() as conn:
        await conn.execute("UPDATE ceremonies SET status = 'closed' WHERE slug = %s", (slug,))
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


def test_qr_codes_are_available_from_the_release_date_onward():
    assert services.qr_codes_available(date(2027, 5, 24))
    assert not services.qr_codes_available(date(2027, 5, 23))
    assert services.qr_codes_available(date(2027, 5, 25))


def test_qr_release_queues_one_notification_per_student(client, monkeypatch):
    profile_lookups = []

    async def get_student(_client, student_id):
        profile_lookups.append(student_id)
        index = int(student_id) - 900000000
        return {"student_kerb": f"s{index:04d}", "display_name": f"Student {index:04d}"}

    monkeypatch.setattr(services, "_get_atlas_student", get_student)

    async def queue_twice_and_read():
        async with await services.connect() as conn:
            first = await services.queue_qr_release_notifications(conn, date(2027, 5, 24))
            second = await services.queue_qr_release_notifications(conn, date(2027, 5, 24))
            cur = await conn.execute(
                """SELECT count(*) AS count, min(payload->>'to') AS recipient
                   FROM outbox
                   WHERE topic = 'email.qr_codes_released'
                     AND idempotency_key = %s""",
                (f"qr-release:{SLUG}:900000004",),
            )
            notification = await cur.fetchone()
            return first, second, notification

    first, second, notification = asyncio.run(queue_twice_and_read())
    assert first > 0
    assert second == 0
    assert notification == {"count": 1, "recipient": "s0004@mit.edu"}
    assert len(profile_lookups) == first


def test_qr_release_notification_email_content(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(services.smtplib, "SMTP", FakeSMTP)
    services._send_email(
        "email.qr_codes_released",
        {
            "to": "s0001@mit.edu",
            "name": "Student 0001",
            "ceremony": "Undergraduate Commencement",
            "count": 4,
        },
    )

    assert sent[0]["To"] == "s0001@mit.edu"
    assert "QR codes are available" in sent[0]["Subject"]
    assert "released in the Commencement app" in sent[0].get_content()


def test_additional_ticket_email_says_tickets_were_added(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(services.smtplib, "SMTP", FakeSMTP)
    services._send_email(
        "email.allocation_changed",
        {
            "to": "s0001@mit.edu",
            "name": "Student 0001",
            "ceremony": "Undergraduate Commencement",
            "old": 4,
            "new": 6,
            "requested": 8,
        },
    )

    assert "tickets added to your account" in sent[0]["Subject"]
    assert "2 guest ticket(s) have been added to your account" in sent[0].get_content()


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
    asyncio.run(_check_allocation_rules(SLUG))


async def _check_allocation_rules(slug):
    """After a final round: guarantee and request bounds hold, every round respected capacity,
    and no seats are left free while requests are unmet."""
    async with await services.connect() as conn:
        await services.run_allocation(conn, slug)
        cur = await conn.execute(
            """SELECT r.num_requested, r.num_assigned, c.baseline_per_student AS b
               FROM ticket_requests r JOIN ceremonies c ON c.id = r.ceremony_id
               WHERE c.slug = %s AND r.active""", (slug,))
        for row in await cur.fetchall():
            assert min(row["num_requested"], row["b"]) <= row["num_assigned"] <= row["num_requested"]
        cur = await conn.execute(
            """SELECT a.pool_before, a.pool_after FROM allocation_runs a
               JOIN ceremonies c ON c.id = a.ceremony_id WHERE c.slug = %s""", (slug,))
        for run in await cur.fetchall():
            assert run["pool_after"] >= min(0, run["pool_before"])        # never made an overage worse
            if run["pool_before"] <= 0:
                assert run["pool_after"] == run["pool_before"]            # nothing handed out while over
        s = await services.summary(conn, slug)
    assert s["pool"] == 0 or s["unmet_tickets"] == 0
    assert s["pool"] == max(0, s["capacity"] - s["assigned"])
    assert s["over_capacity"] == max(0, s["assigned"] - s["capacity"])


def test_baseline_top_up_goes_over_capacity_and_releases_pay_it_off(client):
    """Student X: raised back to the baseline while no seats are free (report change, 2026-12)."""
    slug = "test-overage"
    asyncio.run(cli.seed(slug, 30, worst_case=True))
    try:
        async def fill_venue():          # make capacity exactly what's held: no free seats
            async with await services.connect() as conn:
                await conn.execute(
                    """UPDATE ceremonies c SET capacity = (SELECT sum(num_assigned) FROM ticket_requests r
                                                          WHERE r.ceremony_id = c.id)
                       WHERE slug = %s""", (slug,))
                await conn.commit()
                cur = await conn.execute(
                    """SELECT r.student_id::text AS sid, r.num_requested, r.num_assigned
                       FROM ticket_requests r JOIN ceremonies c ON c.id = r.ceremony_id
                       WHERE c.slug = %s ORDER BY r.student_id""", (slug,))
                return await cur.fetchall()
        rows = asyncio.run(fill_venue())
        donor = next(r for r in rows if r["num_requested"] < BASELINE_TICKETS)
        waiting = [r for r in rows if r["num_requested"] > BASELINE_TICKETS]

        def put(sid, n):
            h = {"X-Dev-Student-Id": sid}
            v = client.get(f"/api/v1/ceremonies/{slug}/my-request", headers=h).json()["version"]
            r = client.put(f"/api/v1/ceremonies/{slug}/my-request", headers=h, json={"requested": n, "version": v})
            assert r.status_code == 200
            return r.json()

        def summary():
            return client.get(f"/admin/v1/ceremonies/{slug}/summary").json()

        def round_():
            return client.post(f"/admin/v1/ceremonies/{slug}/runs", json={}).json()

        # The donor raises back to 4: topped up at once, the venue is now over capacity.
        me = put(donor["sid"], BASELINE_TICKETS)
        assert me["assigned"] == BASELINE_TICKETS and me["status"] == "confirmed"
        over = BASELINE_TICKETS - donor["num_assigned"]
        assert summary()["over_capacity"] == over
        assert round_()["students_changed"] == 0

        # The first `over` released tickets are destroyed: nobody gains.
        for r in waiting[:over]:
            put(r["sid"], BASELINE_TICKETS - 1)
        run = round_()
        assert run["students_changed"] == 0 and run["pool_before"] == 0
        assert summary()["over_capacity"] == 0

        # The next released ticket goes to someone still waiting.
        put(waiting[over]["sid"], BASELINE_TICKETS - 1)
        run = round_()
        assert run["pool_before"] == 1 and run["students_changed"] == 1 and run["pool_after"] == 0
        asyncio.run(_check_allocation_rules(slug))
    finally:
        asyncio.run(_close_test_ceremony(slug))
