"""Developer commands.

  python -m tickets.cli migrate
  python -m tickets.cli seed --students 1100 [--worst-case]
  python -m tickets.cli run-allocation undergrad-2027 [--dry-run]
  python -m tickets.cli summary undergrad-2027
"""
import argparse
import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tickets import jobs, services
from tickets.mock_atlas import resolve_student


async def migrate() -> None:
    async with await services.connect() as conn:
        await conn.execute((Path(__file__).parent / "schema.sql").read_text())
        cur = await conn.execute("SELECT to_regclass('procrastinate_jobs') IS NOT NULL AS ok")
        has_queue = (await cur.fetchone())["ok"]
        await conn.commit()
    if not has_queue:
        async with jobs.app.open_async():
            await jobs.app.schema_manager.apply_schema_async()
    print("schema ready")


async def seed(slug: str, n: int, worst_case: bool) -> None:
    """Reset one ceremony and fill it with n fake students (reproducible: fixed random seed)."""
    rng = random.Random(42)

    def wanted() -> int:
        x = rng.random()
        if worst_case:  # the report's benchmark mix: 30% donors, 70% requesters
            return rng.choice([1, 2, 3]) if x < 0.3 else rng.choice([5, 6, 7, 8])
        if x < 0.15:
            return rng.choice([1, 2, 3])          # donors
        if x < 0.75:
            return 4                              # happy with the baseline
        return rng.choice([5, 5, 6, 6, 7, 8])     # want more

    async with await services.connect() as conn:
        async with conn.transaction():
            cur = await conn.execute(
                """INSERT INTO ceremonies (slug, name, freeze_at, status)
                   VALUES (%s, %s, %s, 'redistributing')
                   ON CONFLICT (slug) DO UPDATE SET status = 'redistributing', freeze_at = EXCLUDED.freeze_at
                   RETURNING id""",
                (slug, "Undergraduate Commencement", datetime.now(timezone.utc) + timedelta(days=60)),
            )
            cid = (await cur.fetchone())["id"]
            await conn.execute("DELETE FROM outbox")
            await conn.execute(
                "DELETE FROM allocation_changes WHERE run_id IN (SELECT id FROM allocation_runs WHERE ceremony_id = %s)",
                (cid,))
            for table in ("allocation_runs", "request_events", "ticket_requests"):
                await conn.execute(f"DELETE FROM {table} WHERE ceremony_id = %s", (cid,))

            students = [resolve_student(f"9{i:08d}") for i in range(n)]
            async with conn.cursor() as cur:
                await cur.executemany(
                    """INSERT INTO students (student_id, student_kerb, display_name, email, arm_eligible)
                       VALUES (%(student_id)s, %(student_kerb)s, %(display_name)s, %(email)s, %(arm_eligible)s)
                       ON CONFLICT (student_id) DO NOTHING""",
                    students,
                )
                rows = []
                for s in students:
                    w = wanted()
                    rows.append((cid, s["student_id"], w, min(w, 4)))
                await cur.executemany(
                    """INSERT INTO ticket_requests (ceremony_id, student_id, num_requested, num_assigned)
                       VALUES (%s, %s, %s, %s)""",
                    rows,
                )
    print(f"seeded {n} students into {slug} (student IDs 900000000 .. 9{n - 1:08d})")


async def run(slug: str, dry_run: bool) -> None:
    async with await services.connect() as conn:
        print(json.dumps(await services.run_allocation(conn, slug, dry_run=dry_run), indent=2))


async def show_summary(slug: str) -> None:
    async with await services.connect() as conn:
        print(json.dumps(await services.summary(conn, slug), indent=2, default=str))


def main() -> None:
    p = argparse.ArgumentParser(prog="tickets.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    s = sub.add_parser("seed")
    s.add_argument("--slug", default="undergrad-2027")
    s.add_argument("--students", type=int, default=1100)
    s.add_argument("--worst-case", action="store_true")
    r = sub.add_parser("run-allocation")
    r.add_argument("slug")
    r.add_argument("--dry-run", action="store_true")
    m = sub.add_parser("summary")
    m.add_argument("slug")
    a = p.parse_args()

    if a.cmd == "migrate":
        asyncio.run(migrate())
    elif a.cmd == "seed":
        asyncio.run(seed(a.slug, a.students, a.worst_case))
    elif a.cmd == "run-allocation":
        asyncio.run(run(a.slug, a.dry_run))
    elif a.cmd == "summary":
        asyncio.run(show_summary(a.slug))


if __name__ == "__main__":
    main()
