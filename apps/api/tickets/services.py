"""Database operations: student edits, allocation rounds, email outbox (design doc §8, §11)."""
from __future__ import annotations

import asyncio
import json
import secrets
import smtplib
from datetime import date, datetime, timezone
from email.message import EmailMessage
from zoneinfo import ZoneInfo

import httpx
import psycopg
from psycopg.rows import dict_row

from tickets.domain.allocation import ALGORITHM_VERSION, Claim, redistribute
from tickets.qr_codes import to_data_uri
from tickets.settings import settings

EDITABLE_PHASES = ("collecting", "redistributing")
QR_CODES_AVAILABLE_ON = date(2027, 5, 24)


def qr_codes_available(today: date | None = None) -> bool:
    current_date = today or datetime.now(ZoneInfo(settings.timezone)).date()
    return current_date >= QR_CODES_AVAILABLE_ON


class NotFound(Exception):
    pass


class Conflict(Exception):
    """409: request is frozen, or the client sent a stale version."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


async def connect() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(settings.database_url, row_factory=dict_row)


# --------------------------------------------------------------------------- reads

async def get_my_request(conn, slug: str, student_id: str) -> dict:
    cur = await conn.execute(
        """
        SELECT c.slug AS ceremony, c.status AS phase, c.baseline_per_student AS baseline,
               c.max_request, c.freeze_at, r.num_requested AS requested,
               r.num_assigned AS assigned, r.version,
               (SELECT max(finished_at) FROM allocation_runs WHERE ceremony_id = c.id) AS last_run_at,
               (SELECT max(e.at) FROM request_events e
                 WHERE e.ceremony_id = c.id AND e.student_id = r.student_id
                   AND e.new_requested > coalesce(e.old_requested, 0)) AS last_increase_at
        FROM ticket_requests r
        JOIN ceremonies c ON c.id = r.ceremony_id
        WHERE c.slug = %s AND r.student_id = %s AND r.active   -- primary-key lookup
        """,
        (slug, student_id),
    )
    row = await cur.fetchone()
    if row is None:
        raise NotFound(f"No ticket request for student {student_id} in {slug}")
    row["status"] = _status(row)
    return row


async def get_my_tickets(conn, slug: str, student_id: str) -> list[dict]:
    async with conn.transaction():
        cur = await conn.execute(
            """
            SELECT c.id AS ceremony_id, r.num_assigned
            FROM ceremonies c
            JOIN ticket_requests r ON r.ceremony_id = c.id
            WHERE c.slug = %s AND r.student_id = %s AND r.active
            FOR SHARE OF c
            FOR UPDATE OF r
            """,
            (slug, student_id),
        )
        request = await cur.fetchone()
        if request is None:
            raise NotFound(f"No ticket request for student {student_id} in {slug}")

        cur = await conn.execute(
            """SELECT id, token FROM guest_tickets
               WHERE ceremony_id = %s AND student_id = %s ORDER BY id FOR UPDATE""",
            (request["ceremony_id"], student_id),
        )
        tickets = await cur.fetchall()
        assigned = request["num_assigned"]
        if len(tickets) > assigned:
            removed_ids = [ticket["id"] for ticket in tickets[assigned:]]
            await conn.execute("DELETE FROM guest_tickets WHERE id = ANY(%s)", (removed_ids,))
            tickets = tickets[:assigned]

        for _ in range(assigned - len(tickets)):
            cur = await conn.execute(
                """INSERT INTO guest_tickets (ceremony_id, student_id, token)
                   VALUES (%s, %s, %s) RETURNING id, token""",
                (request["ceremony_id"], student_id, secrets.token_urlsafe(32)),
            )
            tickets.append(await cur.fetchone())

    return tickets


def _status(r: dict) -> str:
    if r["requested"] < r["baseline"]:
        return "released"
    if r["assigned"] >= r["requested"]:
        return "confirmed"
    ran_since_increase = r["last_run_at"] and (
        r["last_increase_at"] is None or r["last_run_at"] > r["last_increase_at"]
    )
    return "partial" if ran_since_increase else "pending"


async def summary(conn, slug: str) -> dict:
    cur = await conn.execute(
        """
        SELECT c.id, c.status, c.capacity,
               coalesce(sum(r.num_assigned), 0) AS assigned,
               count(*) FILTER (WHERE r.active AND r.num_requested > r.num_assigned) AS unmet_students,
               coalesce(sum(r.num_requested - r.num_assigned) FILTER (WHERE r.active), 0) AS unmet_tickets
        FROM ceremonies c LEFT JOIN ticket_requests r ON r.ceremony_id = c.id
        WHERE c.slug = %s GROUP BY c.id
        """,
        (slug,),
    )
    row = await cur.fetchone()
    if row is None:
        raise NotFound(slug)
    # Tickets free for the next round, and tickets held beyond capacity because of the
    # baseline guarantee (released tickets pay these off before any are handed out again).
    row["pool"] = max(0, row["capacity"] - row["assigned"])
    row["over_capacity"] = max(0, row["assigned"] - row["capacity"])
    return row


# --------------------------------------------------------------------------- student edit (§8)

async def update_request(conn, slug: str, student_id: str, requested: int,
                         expected_version: int, source: str = "commencement_page") -> dict:
    async with conn.transaction():
        await conn.execute("SET LOCAL lock_timeout = '5s'")
        cur = await conn.execute(
            "SELECT id, status, max_request, baseline_per_student FROM ceremonies WHERE slug = %s FOR SHARE",
            (slug,),
        )
        c = await cur.fetchone()
        if c is None:
            raise NotFound(slug)
        if c["status"] not in EDITABLE_PHASES:
            raise Conflict("frozen", "Ticket requests are closed for this ceremony.")
        if not 0 <= requested <= c["max_request"]:
            raise ValueError(f"requested must be between 0 and {c['max_request']}")

        cur = await conn.execute(
            """
            WITH old AS (
              SELECT r.student_id, r.num_requested
              FROM ticket_requests r
              WHERE r.ceremony_id = %(c)s AND r.student_id = %(s)s AND r.active
              FOR UPDATE OF r
            )
            UPDATE ticket_requests r
               SET num_requested = %(n)s,
                   -- releases apply immediately, and so does the baseline guarantee
                   -- (domain.allocation.guaranteed), even if it puts the ceremony over capacity
                   num_assigned  = GREATEST(LEAST(r.num_assigned, %(n)s), LEAST(%(n)s, %(b)s)),
                   version       = r.version + 1,
                   updated_at    = now()
              FROM old
             WHERE r.ceremony_id = %(c)s AND r.student_id = old.student_id AND r.version = %(v)s
            RETURNING r.student_id, old.num_requested AS old_requested
            """,
            {"c": c["id"], "s": student_id, "n": requested, "v": expected_version,
             "b": c["baseline_per_student"]},
        )
        row = await cur.fetchone()
        if row is None:
            raise Conflict("stale-version", "Your request changed elsewhere; reload and try again.")
        await conn.execute(
            """INSERT INTO request_events (ceremony_id, student_id, old_requested, new_requested, source, actor)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (c["id"], row["student_id"], row["old_requested"], requested, source, student_id),
        )
    return await get_my_request(conn, slug, student_id)


# --------------------------------------------------------------------------- degree application (from Atlas)

async def submit_from_degree_app(conn, slug: str, student: dict, requested: int) -> dict:
    """Atlas forwards the number a student entered in the degree application.

    Creates the student and their request on first submission (starting at
    min(requested, baseline)); later submissions update the request like a student edit.
    """
    async with conn.transaction():
        await conn.execute("SET LOCAL lock_timeout = '5s'")
        cur = await conn.execute(
            """SELECT id, status, max_request, baseline_per_student
               FROM ceremonies WHERE slug = %s FOR SHARE""",
            (slug,),
        )
        c = await cur.fetchone()
        if c is None:
            raise NotFound(slug)
        if c["status"] not in EDITABLE_PHASES:
            raise Conflict("frozen", "Ticket requests are closed for this ceremony.")
        if not 0 <= requested <= c["max_request"]:
            raise ValueError(f"requested must be between 0 and {c['max_request']}")

        # Keep our copy of the student's Atlas profile up to date.
        await conn.execute(
            """INSERT INTO students (student_id, student_kerb, display_name, email, arm_eligible)
               VALUES (%(student_id)s, %(student_kerb)s, %(display_name)s, %(email)s, %(arm_eligible)s)
               ON CONFLICT (student_id) DO UPDATE
                 SET student_kerb = EXCLUDED.student_kerb, display_name = EXCLUDED.display_name,
                     email = EXCLUDED.email, arm_eligible = EXCLUDED.arm_eligible""",
            student,
        )
        cur = await conn.execute(
            """SELECT num_requested FROM ticket_requests
               WHERE ceremony_id = %s AND student_id = %s FOR UPDATE""",
            (c["id"], student["student_id"]),
        )
        existing = await cur.fetchone()
        if existing is None:
            await conn.execute(
                """INSERT INTO ticket_requests (ceremony_id, student_id, num_requested, num_assigned)
                   VALUES (%s, %s, %s, LEAST(%s, %s))""",
                (c["id"], student["student_id"], requested, requested, c["baseline_per_student"]),
            )
        else:
            await conn.execute(
                """UPDATE ticket_requests
                      SET num_requested = %(n)s,
                          -- releases and the baseline guarantee apply immediately
                          -- (domain.allocation.guaranteed); a withdrawn request starts at min(n, b)
                          num_assigned  = CASE WHEN active
                                               THEN GREATEST(LEAST(num_assigned, %(n)s), LEAST(%(n)s, %(b)s))
                                               ELSE LEAST(%(n)s, %(b)s) END,
                          active        = TRUE,
                          version       = version + 1,
                          updated_at    = now()
                    WHERE ceremony_id = %(c)s AND student_id = %(s)s""",
                {"n": requested, "b": c["baseline_per_student"], "c": c["id"], "s": student["student_id"]},
            )
        await conn.execute(
            """INSERT INTO request_events (ceremony_id, student_id, old_requested, new_requested, source, actor)
               VALUES (%s, %s, %s, %s, 'degree_app', 'atlas')""",
            (c["id"], student["student_id"], existing and existing["num_requested"], requested),
        )
    return await get_my_request(conn, slug, student["student_id"])


# --------------------------------------------------------------------------- allocation round (§7, §8)

async def run_allocation(conn, slug: str, kind: str = "manual", dry_run: bool = False) -> dict:
    started = datetime.now(timezone.utc)
    async with conn.transaction():
        # The report's "LOCK DATABASE", per ceremony: waits for in-flight edits, blocks new ones.
        cur = await conn.execute("SELECT * FROM ceremonies WHERE slug = %s FOR UPDATE", (slug,))
        c = await cur.fetchone()
        if c is None:
            raise NotFound(slug)

        cur = await conn.execute(
            """SELECT r.student_id, r.num_requested, r.num_assigned, r.active, s.email, s.display_name
               FROM ticket_requests r JOIN students s ON s.student_id = r.student_id
               WHERE r.ceremony_id = %s""",
            (c["id"],),
        )
        rows = await cur.fetchall()
        capacity = c["capacity"]
        claims = [Claim(r["student_id"], r["num_requested"] if r["active"] else 0, r["num_assigned"])
                  for r in rows]
        seed = secrets.token_bytes(32)
        result = redistribute(claims, capacity, seed, c["baseline_per_student"])

        by_id = {r["student_id"]: r for r in rows}
        changed = [(sid, by_id[sid]["num_assigned"], new)
                   for sid, new in result.assigned.items() if new != by_id[sid]["num_assigned"]]
        out = {
            "ceremony": slug, "kind": kind, "dry_run": dry_run, "capacity": capacity,
            "pool_before": result.pool_before, "pool_after": result.pool_after,
            "over_capacity": result.over_capacity,
            "students_changed": len(changed), "lottery_winners": len(result.lottery_winners),
        }
        if dry_run:
            return out  # read-only; nothing written

        cur = await conn.execute(
            """INSERT INTO allocation_runs (ceremony_id, kind, algorithm_version, rng_seed, capacity,
                                            pool_before, pool_after, students_changed, started_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (c["id"], kind, ALGORITHM_VERSION, seed, capacity, result.pool_before,
             result.pool_after, len(changed), started),
        )
        run_id = (await cur.fetchone())["id"]
        out["run_id"] = run_id
        if not changed:
            return out

        await conn.execute(
            """UPDATE ticket_requests t
                  SET num_assigned = v.a, last_run_id = %s, updated_at = now()
                 FROM unnest(%s::bpchar[], %s::int[]) AS v(id, a)
                WHERE t.ceremony_id = %s AND t.student_id = v.id""",
            (run_id, [s for s, _, _ in changed], [n for _, _, n in changed], c["id"]),
        )
        async with conn.cursor() as cur:
            await cur.executemany(
                """INSERT INTO allocation_changes (run_id, student_id, old_assigned, new_assigned, via_lottery)
                   VALUES (%s, %s, %s, %s, %s)""",
                [(run_id, s, o, n, s in result.lottery_winners) for s, o, n in changed],
            )
            await cur.executemany(
                """INSERT INTO outbox (topic, idempotency_key, payload) VALUES (%s, %s, %s)
                   ON CONFLICT (idempotency_key) DO NOTHING""",
                [("email.allocation_changed", f"run:{run_id}:student:{s}",
                  json.dumps({"to": by_id[s]["email"], "name": by_id[s]["display_name"],
                              "ceremony": c["name"], "old": o, "new": n,
                              "requested": by_id[s]["num_requested"]}))
                 for s, o, n in changed if n > o],   # only email students who gained tickets
            )
    return out


async def redistributing_ceremonies(conn) -> list[str]:
    cur = await conn.execute("SELECT slug FROM ceremonies WHERE status = 'redistributing'")
    return [r["slug"] for r in await cur.fetchall()]


# --------------------------------------------------------------------------- QR code release notifications

async def _get_atlas_student(client: httpx.AsyncClient, student_id: str) -> dict:
    response = await client.get(f"/atlas/{student_id}")
    response.raise_for_status()
    return response.json()


async def queue_qr_release_notifications(conn, today: date | None = None) -> int:
    if not qr_codes_available(today):
        return 0

    async with conn.transaction():
        cur = await conn.execute(
            """SELECT c.slug, c.name, r.student_id::text AS student_id, r.num_assigned
               FROM ceremonies c
               JOIN ticket_requests r ON r.ceremony_id = c.id
               WHERE r.active AND r.num_assigned > 0
                 AND NOT EXISTS (
                   SELECT 1 FROM outbox o
                   WHERE o.idempotency_key =
                     'qr-release:' || c.slug || ':' || rtrim(r.student_id::text)
                 )
               ORDER BY c.slug, r.student_id"""
        )
        students = await cur.fetchall()

    queued = 0
    async with httpx.AsyncClient(base_url=settings.atlas_url, timeout=10) as atlas:
        for student in students:
            student_id = student["student_id"].strip()
            profile = await _get_atlas_student(atlas, student_id)
            idempotency_key = f"qr-release:{student['slug']}:{student_id}"
            async with conn.transaction():
                cur = await conn.execute(
                    """INSERT INTO outbox (topic, idempotency_key, payload)
                       VALUES ('email.qr_codes_released', %s, %s)
                       ON CONFLICT (idempotency_key) DO NOTHING""",
                    (idempotency_key, json.dumps({
                        "to": f"{profile['student_kerb']}@mit.edu",
                        "name": profile["display_name"],
                        "ceremony": student["name"],
                        "count": student["num_assigned"],
                    })),
                )
                queued += cur.rowcount
    return queued


# --------------------------------------------------------------------------- email outbox (§11)

def _send_email(topic: str, payload: dict) -> None:
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = payload["to"]
    if topic == "email.qr_codes_released":
        msg["Subject"] = f"{payload['ceremony']}: your guest ticket QR codes are available"
        msg.set_content(
            f"Hi {payload['name']},\n\n"
            f"Your {payload['count']} guest ticket QR code(s) have been released in the "
            "Commencement app. Sign in to Atlas and open Commencement to view them."
        )
    else:
        added = payload["new"] - payload["old"]
        msg["Subject"] = f"{payload['ceremony']}: guest tickets added to your account"
        still_waiting = payload["requested"] - payload["new"]
        msg.set_content(
            f"Hi {payload['name']},\n\n"
            f"{added} guest ticket(s) have been added to your account. "
            f"You now have {payload['new']} guest tickets.\n"
            + (f"You're still in line for {still_waiting} more.\n" if still_waiting > 0
               else "Your request is now fully met.\n")
            + "\nView your tickets in the Atlas Commencement app."
        )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(msg)


async def deliver_outbox(conn, batch: int = 50) -> int:
    sent = 0
    async with conn.transaction():
        cur = await conn.execute(
            """SELECT id, topic, payload FROM outbox
               WHERE sent_at IS NULL AND attempts < 5
               ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED""",
            (batch,),
        )
        for row in await cur.fetchall():
            try:
                await asyncio.to_thread(_send_email, row["topic"], row["payload"])
                await conn.execute("UPDATE outbox SET sent_at = now() WHERE id = %s", (row["id"],))
                sent += 1
            except Exception as exc:  # retried next minute, up to 5 attempts
                await conn.execute(
                    "UPDATE outbox SET attempts = attempts + 1, last_error = %s WHERE id = %s",
                    (str(exc)[:500], row["id"]),
                )
    return sent
