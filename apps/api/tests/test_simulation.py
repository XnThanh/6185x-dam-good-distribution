"""Simulation tests. The engine and workflow-file tests need no database; the last two do.

Run inside Docker:  docker compose run --rm api pytest tests/test_simulation.py
"""
import asyncio
import csv
import math
import random

import pytest

from globals import BASELINE_TICKETS, TRUE_CAPACITY
from tickets.domain.population import draw_request
from tickets.simulation.engine import Workflow, WorkflowError, activity_plan, raise_size, run_once
from tickets.simulation.workflows import parse

ENV = dict(capacity=TRUE_CAPACITY, baseline=BASELINE_TICKETS, max_request=10, tim_requested=4)


# ------------------------------------------------------------------ population

def test_draw_request_matches_the_original_seed_mix():
    """`cli seed` used to draw requests inline; moving the code must not change any student."""
    def original(rng, b):
        donor_choices = list(range(1, b)) or [0]
        x = rng.random()
        if x < 0.15:
            return rng.choice(donor_choices)
        if x < 0.75:
            return b
        return rng.choice([b + 1, b + 1, b + 2, b + 2, b + 3, b + 4])

    a, b = random.Random(42), random.Random(42)
    assert [draw_request(a, 4) for _ in range(5000)] == [original(b, 4) for _ in range(5000)]


# ------------------------------------------------------------------ activity plan

def test_activity_plan_spreads_changes_within_the_daily_cap():
    rng = random.Random(3)
    for _ in range(300):
        raise_ = rng.randint(0, 100)
        wf = Workflow(graduates=rng.randint(50, 4000), num_days=rng.randint(5, 108),
                      percent_raise=raise_, percent_cut=rng.randint(0, 100 - raise_),
                      day_activity=rng.randint(1, 20))
        try:
            wf.validate()
        except WorkflowError:
            continue
        plan = activity_plan(random.Random(rng.random()), wf)
        a, c = wf.changers(), wf.max_per_day()
        students = [s for day in plan.values() for s in day]
        assert len(students) == len(set(students)) == a          # each changer changes exactly once
        assert all(0 <= s < wf.graduates for s in students)
        assert all(1 <= d <= wf.num_days for d in plan)            # never on day 0
        assert all(1 <= len(day) <= c for day in plan.values())    # at least one, at most the cap
        if a:
            assert math.ceil(a / c) <= len(plan) <= min(wf.num_days, a)


def test_no_raises_or_cuts_changes_nothing():
    r = run_once(Workflow(graduates=1100, percent_raise=0, percent_cut=0), 1, **ENV)
    assert r.students_changed == r.active_days == 0
    assert r.students_fulfilled == 1100                     # 1,100 graduates fit in 11,000 seats


# ------------------------------------------------------------------ runs

@pytest.mark.parametrize("graduates", [1100, 3100, 4000])
def test_run_is_reproducible_and_metrics_add_up(graduates):
    wf = Workflow(graduates=graduates)
    r = run_once(wf, 123, **ENV)
    assert r == run_once(wf, 123, **ENV)                    # same seed, same result
    assert r.students_fulfilled + r.students_unfulfilled == graduates
    assert r.tickets_allocated + r.unfulfilled_tickets == r.tickets_requested  # nobody holds more than asked
    assert r.over_capacity_final == max(0, r.tickets_allocated - TRUE_CAPACITY)
    assert r.students_changed == wf.changers()
    if r.unfulfilled_tickets:                               # someone is short: every seat is in use
        assert r.tickets_allocated >= TRUE_CAPACITY
    if r.over_capacity_day0 == 0 and r.over_capacity_final == 0:
        assert r.tickets_allocated <= TRUE_CAPACITY


def test_control_is_the_guarantee_alone():
    """Control = same final requests, everyone holding only min(requested, 4)."""
    for graduates in (1100, 3100, 4000):
        r = run_once(Workflow(graduates=graduates), 11, **ENV)
        # What the system recovered is exactly the tickets it handed out above the guarantee.
        assert r.control_unfulfilled_tickets - r.unfulfilled_tickets == r.tickets_above_baseline
        assert r.control_students_unfulfilled >= r.students_unfulfilled


def test_raise_weights_shape_the_raise_sizes():
    wf = Workflow(graduates=1100, max_increase=6, increase_weights=[30, 25, 20, 12, 8, 5])
    wf.validate()
    rng = random.Random(0)
    sizes = [raise_size(rng, wf) for _ in range(20000)]
    assert set(sizes) == {1, 2, 3, 4, 5, 6}
    assert abs(sum(s >= 4 for s in sizes) / len(sizes) - 0.25) < 0.02     # +4..+6 about 25%
    assert abs(sizes.count(1) / len(sizes) - 0.30) < 0.02


def test_raises_follow_the_weights_in_a_run():
    # Everyone who changes raises by exactly 1 (weights all on +1); nobody starts above 8,
    # so no raise hits the 10 cap: requests grow by exactly the number of changers.
    base = run_once(Workflow(graduates=1100, percent_raise=0, percent_cut=0), 4, **ENV)
    wf = Workflow(graduates=1100, percent_raise=30, percent_cut=0,
                  max_increase=6, increase_weights=[100, 0, 0, 0, 0, 0])
    wf.validate()
    r = run_once(wf, 4, **ENV)
    assert r.tickets_requested == base.tickets_requested + r.students_changed


def test_raise_and_cut_shares_are_independent():
    # Raisers and cutters are exact counts of graduates, set separately.
    for raise_, cut in [(5, 30), (30, 5), (15, 15), (0, 20), (20, 0)]:
        wf = Workflow(graduates=2100, percent_raise=raise_, percent_cut=cut)
        wf.validate()
        r = run_once(wf, 2, **ENV)
        assert r.students_changed == 2100 * raise_ // 100 + 2100 * cut // 100
    base = run_once(Workflow(graduates=2100, percent_raise=0, percent_cut=0), 6, **ENV)
    only_cuts = run_once(Workflow(graduates=2100, percent_raise=0, percent_cut=30), 6, **ENV)
    only_raises = run_once(Workflow(graduates=2100, percent_raise=30, percent_cut=0), 6, **ENV)
    assert only_cuts.tickets_requested < base.tickets_requested < only_raises.tickets_requested


def test_no_extras_while_the_whole_window_is_over_capacity():
    # 4,000 graduates: pre-allocation alone is ~14,800 of 11,000, and decreases can't pay it off.
    r = run_once(Workflow(graduates=4000), 5, **ENV)
    assert r.over_capacity_day0 > 3000 and r.tickets_above_baseline == 0


def test_seats_are_not_scarce_at_1100_graduates():
    r = run_once(Workflow(graduates=1100, percent_raise=40, percent_cut=20, day_activity=10), 9, **ENV)
    assert r.unfulfilled_tickets == 0 and r.students_unfulfilled == 0
    assert r.tickets_above_baseline > 0


# ------------------------------------------------------------------ workflow files

def test_sweep_expands_every_combination():
    wfs, runs = parse("""
        runs = 7
        start_mix = { below = 20, at = 50, above = 30 }
        [sweep]
        graduates = [1100, 2100]
        percent_raise = [5, 15, 30]
    """)
    assert runs == 7 and len(wfs) == 6
    assert {(w.graduates, w.percent_raise) for w in wfs} == {(g, a) for g in (1100, 2100) for a in (5, 15, 30)}
    assert all((w.start_below, w.start_at, w.start_above) == (20, 50, 30) for w in wfs)


def test_start_mix_can_be_swept():
    wfs, _ = parse("""
        graduates = 1100
        [sweep]
        start_mix = [{ below = 15, at = 60, above = 25 }, { below = 30, at = 40, above = 30 }]
    """)
    assert [(w.start_below, w.start_above) for w in wfs] == [(15, 25), (30, 30)]


@pytest.mark.parametrize("text, message", [
    ("graduates = 1100\nactivty = 30", "unknown setting"),
    ("graduates = 1100\npercent_raise = 60\npercent_cut = 50", "can't be more than 100"),
    ("graduates = 1100\npercent_increase = 60", "replaced by percent_raise"),
    ("graduates = 1100\nactivity = 30", "replaced by percent_raise \\+ percent_cut"),
    ("graduates = 1100\nstart_mix = { below = 10, at = 10, above = 10 }", "add up to 100"),
    ("graduates = 1100\nday_activity = 0", "0 changes a day"),
    ("graduates = 1100\npercent_raise = 60\npercent_cut = 40\nday_activity = 1\nnum_days = 50", "need 100 days"),
    ("percent_raise = 30", "graduates must be set"),
    ("graduates = 1100\nruns = 0", "runs must be"),
    ("graduates = 1100\nmax_increase = 6\nincrease_weights = [50, 50]", "needs 6 entries"),
    ("graduates = 1100\nmax_increase = 2\nincrease_weights = [50, 40]", "adding up to 100"),
])
def test_bad_workflows_are_rejected(text, message):
    with pytest.raises(WorkflowError, match=message):
        parse(text)


@pytest.mark.parametrize("name, settings", [
    ("sweep.toml", 1), ("sweep_raise6.toml", 1), ("study_supply_demand.toml", 9), ("study_start_mix.toml", 5)])
def test_example_workflow_files_load(name, settings):
    wfs, runs = parse(open(f"workflows/{name}").read())
    assert sorted({w.graduates for w in wfs}) == [1100, 1600, 2100, 2600, 3100, 3600, 4000]
    assert len(wfs) == 7 * settings and len(set(wfs)) == len(wfs) and runs == 50


def test_study_files_share_the_center_point():
    """The center point appears in every study file, so its runs are shared, not repeated."""
    center = set(parse(open("workflows/sweep_raise6.toml").read())[0])
    for name in ("study_supply_demand.toml", "study_start_mix.toml"):
        assert center <= set(parse(open(f"workflows/{name}").read())[0])


# ------------------------------------------------------------------ database (needs Postgres)

def test_results_are_stored_summarised_exported_and_replayable(tmp_path):
    from tickets import cli, services
    from tickets.simulation import store

    # A setting no real study uses, so this test's workflow never mixes with yours.
    wfs, _ = parse("graduates = 200\nnum_days = 17\npercent_raise = 25\npercent_cut = 15\nday_activity = 7\n"
                   "max_increase = 4\nincrease_weights = [40, 30, 20, 10]")

    async def scenario():
        await cli.migrate()
        async with await services.connect() as conn:
            await conn.execute(
                """DELETE FROM sim_results WHERE workflow_id IN
                     (SELECT id FROM sim_workflows WHERE graduates = 200 AND num_days = 17)""")
            await conn.execute("DELETE FROM sim_workflows WHERE graduates = 200 AND num_days = 17")
            await conn.commit()
            first = await store.simulate(conn, wfs, 3, progress=lambda _: None)
            again = await store.simulate(conn, wfs, 5, progress=lambda _: None)   # tops up to 5
            same = await store.simulate(conn, wfs, 4, progress=lambda _: None)    # already has 5: no new runs
            out = tmp_path / "summary.csv"
            await store.export(conn, out)
            raw = tmp_path / "runs.csv"
            await store.export(conn, raw, raw=True)
            cur = await conn.execute("SELECT id FROM sim_results WHERE workflow_id = %s ORDER BY id",
                                     (first[0]["workflow_id"],))
            ids = [r["id"] for r in await cur.fetchall()]
            stored, rerun = await store.replay(conn, ids[0])
            # Leave no test rows behind in your real results.
            await conn.execute("DELETE FROM sim_results WHERE workflow_id = %s", (first[0]["workflow_id"],))
            await conn.execute("DELETE FROM sim_workflows WHERE id = %s", (first[0]["workflow_id"],))
            await conn.commit()
            return first, again, same, out, raw, ids, stored, rerun

    first, again, same, out, raw, ids, stored, rerun = asyncio.run(scenario())
    assert first[0]["workflow_id"] == again[0]["workflow_id"]      # same settings, same workflow
    assert (first[0]["runs"], again[0]["runs"], same[0]["runs"]) == (3, 5, 5) and len(ids) == 5
    assert all(stored[k] == v for k, v in rerun.as_dict().items())  # replay reproduces the run
    with open(out) as f:
        rows = [r for r in csv.DictReader(f) if r["workflow_id"] == str(first[0]["workflow_id"])]
    assert rows and rows[0]["runs"] == "5" and rows[0]["control_unfulfilled_tickets_mean"]
    assert rows[0]["increase_weights"] == "[40, 30, 20, 10]" and rows[0]["sim_version"] == "sim-1.2"
    assert (rows[0]["percent_raise"], rows[0]["percent_cut"], rows[0]["activity"]) == ("25", "15", "40")
    with open(raw) as f:
        assert sum(1 for r in csv.DictReader(f) if r["workflow_id"] == str(first[0]["workflow_id"])) == 5
