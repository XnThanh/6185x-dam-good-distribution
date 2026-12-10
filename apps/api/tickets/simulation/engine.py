"""One simulated redistribution window, entirely in memory.

Uses the same allocation rules as the real system (domain.allocation.guaranteed and
redistribute), so results reflect the code students would actually be served by.

A run:
  day 0      every graduate submits the degree application (requests drawn from the start
             mix; Tim Beaver is student 0 and asks for TIM_BEAVER_REQUESTED). Each holds the
             pre-allocation min(requested, baseline); then the first round runs.
  days 1..N  the activity plan (below) says which students change their request on each day.
             Changes apply at once (releases, and the top-up to the baseline guarantee);
             one round runs at the end of each day, with random tie-breaks.
  close      metrics are taken from the final allocation.
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import asdict, dataclass

from tickets.domain.allocation import Claim, guaranteed, redistribute
from tickets.domain.population import START_ABOVE, START_AT, START_BELOW, draw_request

# Bump when the simulation model changes, so results from different models are never mixed.
# sim-1.1: weighted raise sizes (increase_weights) and the control metrics.
# sim-1.2: raise and cut shares set independently (percent_raise, percent_cut) instead of
#          activity split by percent_increase/percent_decrease.
SIM_VERSION = "sim-1.2"


class WorkflowError(ValueError):
    """A workflow whose settings can't be simulated."""


@dataclass(frozen=True)
class Workflow:
    """One set of simulation settings. Percentages are whole numbers from 0 to 100."""

    graduates: int
    num_days: int = 108          # Fri Feb 5, 2027 (degree app due) to Mon May 24 (requests freeze)
    percent_raise: int = 15      # % of graduates who raise their request (once) after day 0
    percent_cut: int = 15        # % of graduates who lower their request (once) after day 0
    day_activity: int = 5        # at most this % of graduates change on any one day
    max_increase: int = 3        # a raise adds 1..max_increase tickets
    # Chance (in %) of each raise size +1..+max_increase, e.g. (30, 25, 20, 12, 8, 5) for
    # max_increase = 6. None means every size is equally likely.
    increase_weights: tuple[int, ...] | None = None
    max_decrease: int = 3        # a cut removes 1..max_decrease tickets
    start_below: int = START_BELOW   # degree-app mix: % asking for fewer than the baseline,
    start_at: int = START_AT         # % asking for exactly the baseline,
    start_above: int = START_ABOVE   # % asking for more (the three add up to 100)

    def __post_init__(self):
        if isinstance(self.increase_weights, list):      # from TOML or the database
            object.__setattr__(self, "increase_weights", tuple(self.increase_weights))

    def as_dict(self) -> dict:
        return asdict(self)

    def validate(self) -> None:
        pct = ("percent_raise", "percent_cut", "day_activity", "start_below", "start_at", "start_above")
        for name in pct:
            v = getattr(self, name)
            if not (isinstance(v, int) and 0 <= v <= 100):
                raise WorkflowError(f"{name} must be a whole number from 0 to 100 (got {v!r})")
        for name in ("graduates", "num_days", "max_increase", "max_decrease"):
            v = getattr(self, name)
            if not (isinstance(v, int) and v >= 1):
                raise WorkflowError(f"{name} must be a whole number of at least 1 (got {v!r})")
        if self.percent_raise + self.percent_cut > 100:
            raise WorkflowError("percent_raise + percent_cut can't be more than 100 (each student changes once)")
        if self.start_below + self.start_at + self.start_above != 100:
            raise WorkflowError("start_mix below + at + above must add up to 100")
        w = self.increase_weights
        if w is not None:
            if len(w) != self.max_increase:
                raise WorkflowError(f"increase_weights needs {self.max_increase} entries (one per raise "
                                    f"size +1..+{self.max_increase}), got {len(w)}")
            if not all(isinstance(x, int) and x >= 0 for x in w) or sum(w) != 100:
                raise WorkflowError("increase_weights must be whole numbers, 0 or more, adding up to 100")
        changers, per_day = self.changers(), self.max_per_day()
        if changers and per_day == 0:
            raise WorkflowError(
                f"{self.graduates} graduates: day_activity={self.day_activity}% allows 0 changes a day, "
                f"but percent_raise + percent_cut needs {changers}")
        if changers and math.ceil(changers / per_day) > self.num_days:
            raise WorkflowError(
                f"{self.graduates} graduates: {changers} changes at most {per_day} a day "
                f"need {math.ceil(changers / per_day)} days, but num_days is {self.num_days}")

    def raisers(self) -> int:
        """Students who raise their request after day 0."""
        return self.graduates * self.percent_raise // 100

    def cutters(self) -> int:
        """Students who lower their request after day 0."""
        return self.graduates * self.percent_cut // 100

    def changers(self) -> int:
        """Students who change their request after day 0 (each changes once)."""
        return self.raisers() + self.cutters()

    def activity(self) -> int:
        """% of graduates who change their request (sim_workflows.activity)."""
        return self.percent_raise + self.percent_cut

    def max_per_day(self) -> int:
        """Most students who can change on one day."""
        return self.graduates * self.day_activity // 100


@dataclass(frozen=True)
class RunResult:
    seed: int
    tickets_requested: int        # sum of final requests
    tickets_allocated: int        # sum of final allocations (TRUE_CAPACITY, or slightly over)
    unfulfilled_tickets: int      # sum of (requested - allocated) over students still short
    students_fulfilled: int       # allocated >= requested (includes students asking for < baseline)
    students_unfulfilled: int
    tickets_above_baseline: int   # sum of (allocated - baseline) over students holding extras
    over_capacity_day0: int       # pre-allocation beyond capacity on day 0
    over_capacity_final: int      # tickets beyond capacity at close (left to day-of no-shows)
    students_changed: int         # students who changed their request after day 0
    active_days: int              # days on which at least one student changed
    # Control: the same final requests with no redistribution, only the baseline guarantee
    # (everyone holds min(requested, baseline)). control_unfulfilled_tickets - unfulfilled_tickets
    # equals tickets_above_baseline: what the system recovered.
    control_unfulfilled_tickets: int    # sum of (requested - baseline) over students asking for more
    control_students_unfulfilled: int   # students asking for more than the baseline

    def as_dict(self) -> dict:
        return asdict(self)


def activity_plan(rng: random.Random, wf: Workflow) -> dict[int, list[int]]:
    """Which students change on which day: {day: [student index, ...]}.

    1. A = changers, C = most changes allowed on one day.
    2. Pick how many days have activity, D, uniformly from ceil(A / C) (enough days to fit A
       under the cap) to min(num_days, A) (every active day has at least one change).
    3. Pick D distinct days from 1..num_days.
    4. Split A into D parts at D-1 random cut points (each day gets at least one change; every
       split is equally likely), then move any excess above C, one student at a time, to
       random days still under C.
    5. Shuffle the changing students and hand each day its share.
    """
    a, c = wf.changers(), wf.max_per_day()
    students = rng.sample(range(wf.graduates), a)
    if a == 0:
        return {}
    d = rng.randint(math.ceil(a / c), min(wf.num_days, a))
    days = sorted(rng.sample(range(1, wf.num_days + 1), d))
    cuts = sorted(rng.sample(range(1, a), d - 1))
    parts = [hi - lo for lo, hi in zip([0, *cuts], [*cuts, a])]
    excess = sum(max(0, p - c) for p in parts)
    parts = [min(p, c) for p in parts]
    open_days = [i for i, p in enumerate(parts) if p < c]
    while excess:
        i = rng.choice(open_days)
        parts[i] += 1
        excess -= 1
        if parts[i] == c:
            open_days.remove(i)
    rng.shuffle(students)
    plan, start = {}, 0
    for day, n in zip(days, parts):
        plan[day] = students[start:start + n]
        start += n
    return plan


def raise_size(rng: random.Random, wf: Workflow) -> int:
    """How many tickets one raise adds: 1..max_increase, weighted by increase_weights if set."""
    if wf.increase_weights is None:
        return rng.randint(1, wf.max_increase)
    return rng.choices(range(1, wf.max_increase + 1), weights=wf.increase_weights)[0]


def _round_seed(seed: int, day: int) -> bytes:
    return hashlib.sha256(f"{seed}:{day}".encode()).digest()


def run_once(wf: Workflow, seed: int, *, capacity: int, baseline: int, max_request: int,
             tim_requested: int | None = None) -> RunResult:
    """Simulate one redistribution window. The same (workflow, seed) always gives the same result."""
    rng = random.Random(seed)
    n = wf.graduates
    requested = [draw_request(rng, baseline, wf.start_below, wf.start_at) for _ in range(n)]
    if tim_requested is not None:
        requested[0] = tim_requested             # Tim Beaver is student 0, as in `cli seed`
    held = [min(r, baseline) for r in requested]  # pre-allocation
    over_day0 = max(0, sum(held) - capacity)

    def allocation_round(day: int) -> None:
        claims = [Claim(i, requested[i], held[i]) for i in range(n)]
        result = redistribute(claims, capacity, _round_seed(seed, day), baseline)
        for i, a in result.assigned.items():
            held[i] = a

    allocation_round(0)

    # Each changing student is a raiser or a cutter (exact counts), decided before scheduling.
    plan = activity_plan(rng, wf)
    changing = sorted(s for day in plan.values() for s in day)
    order = rng.sample(changing, len(changing))
    raisers = set(order[:wf.raisers()])

    for day in sorted(plan):
        for s in plan[day]:
            if s in raisers:
                new = min(max_request, requested[s] + raise_size(rng, wf))
            else:
                new = max(0, requested[s] - rng.randint(1, wf.max_decrease))
            requested[s] = new
            held[s] = guaranteed(held[s], new, baseline)
        # A round only matters on days something changed: after any round, either the pool is
        # empty or every request is met, so an unchanged day's round is a no-op.
        allocation_round(day)

    total = sum(held)
    return RunResult(
        seed=seed,
        tickets_requested=sum(requested),
        tickets_allocated=total,
        unfulfilled_tickets=sum(max(0, r - h) for r, h in zip(requested, held)),
        students_fulfilled=sum(1 for r, h in zip(requested, held) if h >= r),
        students_unfulfilled=sum(1 for r, h in zip(requested, held) if h < r),
        tickets_above_baseline=sum(max(0, h - baseline) for h in held),
        over_capacity_day0=over_day0,
        over_capacity_final=max(0, total - capacity),
        students_changed=len(changing),
        active_days=len(plan),
        control_unfulfilled_tickets=sum(max(0, r - baseline) for r in requested),
        control_students_unfulfilled=sum(1 for r in requested if r > baseline),
    )
