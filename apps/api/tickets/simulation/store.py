"""Run workflows and keep the results in Postgres (tables sim_workflows, sim_results; view sim_summary)."""
from __future__ import annotations

import csv
import hashlib
import json
import secrets
import time
from collections.abc import Callable
from pathlib import Path

from globals import BASELINE_TICKETS, MAX_REQUEST, TIM_BEAVER_REQUESTED, TRUE_CAPACITY
from tickets.domain.allocation import ALGORITHM_VERSION
from tickets.simulation.engine import SIM_VERSION, RunResult, Workflow, run_once

METRICS = [
    "tickets_requested", "tickets_allocated", "unfulfilled_tickets", "students_fulfilled",
    "students_unfulfilled", "tickets_above_baseline", "over_capacity_day0", "over_capacity_final",
    "students_changed", "active_days", "control_unfulfilled_tickets", "control_students_unfulfilled",
]


def environment() -> dict:
    """Everything besides the workflow that a result depends on."""
    return {
        "capacity": TRUE_CAPACITY, "baseline": BASELINE_TICKETS, "max_request": MAX_REQUEST,
        "tim_requested": TIM_BEAVER_REQUESTED,
        "algorithm_version": ALGORITHM_VERSION, "sim_version": SIM_VERSION,
    }


def identity(wf: Workflow, env: dict) -> tuple[dict, str]:
    """The full settings a workflow's results depend on, and their hash (sim_workflows.settings_hash)."""
    settings = {**wf.as_dict(), **env}
    return settings, hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()


def run(wf: Workflow, seed: int, env: dict) -> RunResult:
    return run_once(wf, seed, capacity=env["capacity"], baseline=env["baseline"],
                    max_request=env["max_request"], tim_requested=env["tim_requested"])


async def save_workflow(conn, wf: Workflow, env: dict) -> int:
    settings, digest = identity(wf, env)
    cur = await conn.execute(
        """INSERT INTO sim_workflows (settings_hash, graduates, num_days, activity, day_activity,
                                      percent_raise, percent_cut, max_increase, max_decrease,
                                      start_below, start_at, start_above, capacity, baseline,
                                      max_request, algorithm_version, sim_version, settings,
                                      increase_weights)
           VALUES (%(h)s, %(graduates)s, %(num_days)s, %(activity)s, %(day_activity)s,
                   %(percent_raise)s, %(percent_cut)s, %(max_increase)s, %(max_decrease)s,
                   %(start_below)s, %(start_at)s, %(start_above)s, %(capacity)s, %(baseline)s,
                   %(max_request)s, %(algorithm_version)s, %(sim_version)s, %(settings)s,
                   %(weights)s)
           ON CONFLICT (settings_hash) DO UPDATE SET settings_hash = EXCLUDED.settings_hash
           RETURNING id""",
        {**settings, "h": digest, "settings": json.dumps(settings), "activity": wf.activity(),
         "weights": list(wf.increase_weights) if wf.increase_weights else None},
    )
    return (await cur.fetchone())["id"]


async def simulate(conn, workflows: list[Workflow], runs: int,
                   progress: Callable[[str], None] = print) -> list[dict]:
    """Bring each workflow up to `runs` stored runs (only the missing ones are run).

    Returns each workflow's summary row.
    """
    env = environment()
    summaries = []
    for n, wf in enumerate(workflows, 1):
        async with conn.transaction():
            wid = await save_workflow(conn, wf, env)
            cur = await conn.execute("SELECT count(*) AS n FROM sim_results WHERE workflow_id = %s", (wid,))
            missing = max(0, runs - (await cur.fetchone())["n"])
            rows = []
            for _ in range(missing):
                seed = secrets.randbits(63)
                started = time.perf_counter()
                result = run(wf, seed, env)
                rows.append((wid, *[getattr(result, m) for m in ["seed", *METRICS]],
                             round((time.perf_counter() - started) * 1000)))
            async with conn.cursor() as cur:
                if rows:
                    await cur.executemany(
                        f"""INSERT INTO sim_results (workflow_id, seed, {", ".join(METRICS)}, duration_ms)
                            VALUES ({", ".join(["%s"] * (len(METRICS) + 3))})""",
                        rows,
                    )
        cur = await conn.execute("SELECT * FROM sim_summary WHERE workflow_id = %s", (wid,))
        s = await cur.fetchone()
        summaries.append(s)
        progress(f"[{n}/{len(workflows)}] workflow {wid}: {wf.graduates} graduates, "
                 f"raise {wf.percent_raise}% cut {wf.percent_cut}%, "
                 f"mix {wf.start_below}/{wf.start_at}/{wf.start_above}, raise up to +{wf.max_increase}, "
                 f"{s['runs']} runs ({len(rows)} new) | allocated {s['tickets_allocated_mean']}, "
                 f"unfulfilled tickets {s['unfulfilled_tickets_mean']}, "
                 f"students fulfilled {s['students_fulfilled_mean']}, "
                 f"above baseline {s['tickets_above_baseline_mean']}, "
                 f"control unfulfilled tickets {s['control_unfulfilled_tickets_mean']}, "
                 f"over capacity day 0 / close {s['over_capacity_day0_mean']} / {s['over_capacity_final_mean']}")
    return summaries


async def replay(conn, result_id: int) -> tuple[dict, RunResult]:
    """Rerun a stored run from its seed (to check it, or to dig into it)."""
    cur = await conn.execute(
        """SELECT r.*, w.settings FROM sim_results r JOIN sim_workflows w ON w.id = r.workflow_id
           WHERE r.id = %s""", (result_id,))
    row = await cur.fetchone()
    if row is None:
        raise LookupError(f"no sim_results row {result_id}")
    settings = dict(row["settings"])
    env = {k: settings.pop(k) for k in environment()}
    if env["algorithm_version"] != ALGORITHM_VERSION or env["sim_version"] != SIM_VERSION:
        raise LookupError(f"result {result_id} came from {env['algorithm_version']}/{env['sim_version']}; "
                          f"this code is {ALGORITHM_VERSION}/{SIM_VERSION}")
    return row, run(Workflow(**settings), row["seed"], env)


async def export(conn, path: str | Path, raw: bool = False) -> int:
    """Write sim_summary (or every run, with raw=True) to a CSV file. Returns the row count."""
    if raw:
        query = """SELECT w.sim_version, w.graduates, w.num_days, w.percent_raise, w.percent_cut,
                          w.activity, w.day_activity, w.max_increase, w.increase_weights,
                          w.max_decrease, w.start_below, w.start_at, w.start_above, w.capacity,
                          w.baseline, w.percent_increase, w.percent_decrease, r.*
                   FROM sim_results r JOIN sim_workflows w ON w.id = r.workflow_id
                   ORDER BY r.workflow_id, r.id"""
    else:
        query = "SELECT * FROM sim_summary ORDER BY workflow_id"
    cur = await conn.execute(query)
    rows = await cur.fetchall()
    columns = [c.name for c in cur.description]
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for row in rows:
            w.writerow([row[c] for c in columns])
    return len(rows)
