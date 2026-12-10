"""Developer commands.

  python -m tickets.cli migrate
  python -m tickets.cli seed --students 1100 [--worst-case]
  python -m tickets.cli run-allocation undergrad-2027 [--dry-run]
  python -m tickets.cli summary undergrad-2027
  python -m tickets.cli simulate workflows/sweep.toml [more.toml ...] [--runs 50]
  python -m tickets.cli sim-export results.csv [--raw]
  python -m tickets.cli sim-replay <sim_results id>
"""
import argparse
import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tickets import jobs, services
from globals import (BASELINE_TICKETS, DEFAULT_STUDENT_COUNT, MAX_REQUEST, RANDOM_SEED, TIM_BEAVER,
                     TIM_BEAVER_REQUESTED, TRUE_CAPACITY)
from tickets.domain.population import draw_request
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


async def seed(slug: str, n: int, worst_case: bool, capacity: int = TRUE_CAPACITY) -> None:
    """Reset one ceremony and fill it with n fake students (reproducible: fixed random seed).

    Each student starts with the pre-allocation min(requested, baseline). `capacity` is the
    venue's true seat capacity (globals.TRUE_CAPACITY); tests pass a smaller one.
    """
    rng = random.Random(RANDOM_SEED)
    b = BASELINE_TICKETS
    donor_choices = list(range(1, b)) or [0]           # fewer than the baseline

    def wanted() -> int:
        if worst_case:  # the report's benchmark mix: 30% donors, 70% requesters
            x = rng.random()
            return rng.choice(donor_choices) if x < 0.3 else rng.choice([b + 1, b + 2, b + 3, b + 4])
        return draw_request(rng, b)   # 15% donors, 60% happy with the baseline, 25% want more

    async with await services.connect() as conn:
        async with conn.transaction():
            cur = await conn.execute(
                """INSERT INTO ceremonies (slug, name, freeze_at, status, baseline_per_student, capacity,
                                          max_request)
                   VALUES (%s, %s, %s, 'redistributing', %s, %s, %s)
                   ON CONFLICT (slug) DO UPDATE SET status = 'redistributing', freeze_at = EXCLUDED.freeze_at,
                                                    baseline_per_student = EXCLUDED.baseline_per_student,
                                                    capacity = EXCLUDED.capacity,
                                                    max_request = EXCLUDED.max_request
                   RETURNING id""",
                (slug, "Undergraduate Commencement", datetime.now(timezone.utc) + timedelta(days=60), b,
                 capacity, MAX_REQUEST),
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
                       ON CONFLICT (student_id) DO UPDATE      -- reseeding applies current globals
                         SET student_kerb = EXCLUDED.student_kerb, display_name = EXCLUDED.display_name,
                             email = EXCLUDED.email, arm_eligible = EXCLUDED.arm_eligible""",
                    students,
                )
                rows = []
                for s in students:
                    w = wanted()   # drawn for everyone, so other students' requests don't shift
                    if s["student_id"] == TIM_BEAVER["student_id"]:
                        w = TIM_BEAVER_REQUESTED     # the demo student starts the same every time
                    rows.append((cid, s["student_id"], w, min(w, b)))
                await cur.executemany(
                    """INSERT INTO ticket_requests (ceremony_id, student_id, num_requested, num_assigned)
                       VALUES (%s, %s, %s, %s)""",
                    rows,
                )
    preallocated = sum(r[3] for r in rows)
    print(f"seeded {n} students into {slug} (student IDs 900000000 .. 9{n - 1:08d})")
    print(f"pre-allocation: {preallocated} of {capacity} seats; "
          + (f"over capacity by {preallocated - capacity}" if preallocated > capacity
             else f"{capacity - preallocated} left for the first round"))


async def run(slug: str, dry_run: bool) -> None:
    async with await services.connect() as conn:
        print(json.dumps(await services.run_allocation(conn, slug, dry_run=dry_run), indent=2))


async def simulate(paths: list[str], runs: int | None) -> None:
    from tickets.simulation import store, workflows
    loaded = [(path, *workflows.load(path)) for path in paths]   # check every file before running any
    async with await services.connect() as conn:
        for path, found, file_runs in loaded:
            target = runs or file_runs
            print(f"{path}: {len(found)} workflow(s), {target} runs each (only missing runs are run)")
            await store.simulate(conn, found, target)
    print("done: see the sim_summary view, or export it with `sim-export results.csv`")


async def sim_export(path: str, raw: bool) -> None:
    from tickets.simulation import store
    async with await services.connect() as conn:
        n = await store.export(conn, path, raw=raw)
    print(f"wrote {n} {'runs' if raw else 'workflows'} to {path}")


async def sim_replay(result_id: int) -> None:
    from tickets.simulation import store
    async with await services.connect() as conn:
        stored, rerun = await store.replay(conn, result_id)
    same = all(stored[k] == v for k, v in rerun.as_dict().items())
    print(json.dumps(rerun.as_dict(), indent=2))
    print("matches the stored result" if same else "DIFFERS from the stored result")


async def show_summary(slug: str) -> None:
    async with await services.connect() as conn:
        print(json.dumps(await services.summary(conn, slug), indent=2, default=str))


def main() -> None:
    p = argparse.ArgumentParser(prog="tickets.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    s = sub.add_parser("seed")
    s.add_argument("--slug", default="undergrad-2027")
    s.add_argument("--students", type=int, default=DEFAULT_STUDENT_COUNT)
    s.add_argument("--worst-case", action="store_true")
    r = sub.add_parser("run-allocation")
    r.add_argument("slug")
    r.add_argument("--dry-run", action="store_true")
    m = sub.add_parser("summary")
    m.add_argument("slug")
    sim = sub.add_parser("simulate", help="run workflow files and store the results")
    sim.add_argument("paths", nargs="+", metavar="path")
    sim.add_argument("--runs", type=int, help="runs each workflow should have (overrides the files)")
    ex = sub.add_parser("sim-export", help="write sim_summary (or every run) to CSV")
    ex.add_argument("path")
    ex.add_argument("--raw", action="store_true", help="one row per run instead of per workflow")
    rp = sub.add_parser("sim-replay", help="rerun a stored simulation run from its seed")
    rp.add_argument("result_id", type=int)
    a = p.parse_args()

    if a.cmd == "migrate":
        asyncio.run(migrate())
    elif a.cmd == "seed":
        asyncio.run(seed(a.slug, a.students, a.worst_case))
    elif a.cmd == "run-allocation":
        asyncio.run(run(a.slug, a.dry_run))
    elif a.cmd == "summary":
        asyncio.run(show_summary(a.slug))
    elif a.cmd == "simulate":
        asyncio.run(simulate(a.paths, a.runs))
    elif a.cmd == "sim-export":
        asyncio.run(sim_export(a.path, a.raw))
    elif a.cmd == "sim-replay":
        asyncio.run(sim_replay(a.result_id))


if __name__ == "__main__":
    main()
