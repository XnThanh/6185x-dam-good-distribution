from __future__ import annotations
import random
from collections import defaultdict
from dataclasses import dataclass

# tua-1.1: fixed seat capacity (TRUE_CAPACITY) instead of baseline x students; the
# baseline guarantee may push the total over capacity, and released tickets pay that off first.
ALGORITHM_VERSION = "tua-1.1"

@dataclass(frozen=True, slots=True)
class Claim:
    student_id: str
    requested: int
    assigned: int

@dataclass(frozen=True, slots=True)
class Result:
    assigned: dict[str, int]
    lottery_winners: frozenset[str]
    pool_before: int        # capacity - tickets held at the start of the round; negative = over capacity
    pool_after: int         # same after the round; never below pool_before
    over_capacity: int      # tickets over capacity at the start of the round (0 if none)

class InvariantViolation(Exception):
    pass


def guaranteed(assigned: int, requested: int, baseline: int) -> int:
    """What a student holds right after changing their request, before any round runs.

    Lowering a request releases tickets at once. Every student is guaranteed
    min(requested, baseline), so raising a request back up to the baseline is granted at once,
    even when that puts the ceremony over capacity. Tickets above the baseline only come
    from rounds (redistribute).
    """
    return max(min(assigned, requested), min(requested, baseline))


def redistribute(claims: list[Claim], capacity: int, seed: bytes, baseline: int) -> Result:
    """One allocation round: tailored uniform allocation with a random lottery for the last tier.

    Only tickets above the baseline guarantee are handed out here, and only while the
    pool (capacity minus tickets held) is positive. When the guarantee has put the ceremony
    over capacity, the pool is negative: released tickets first bring it back to zero
    ("destroying" them) and nothing is handed out until it is positive again.
    """
    rng = random.Random(seed)
    assigned = {c.student_id: guaranteed(c.assigned, c.requested, baseline) for c in claims}
    want = {c.student_id: c.requested for c in claims}
    pool = capacity - sum(assigned.values())
    pool_before = pool
    tiers: dict[int, list[str]] = defaultdict(list)
    for sid, a in assigned.items():
        if want[sid] > a:
            tiers[a].append(sid)
    winners: set[str] = set()
    while pool > 0 and tiers:
        t = min(tiers)
        group = sorted(tiers.pop(t))
        if len(group) <= pool:
            for sid in group:
                assigned[sid] = t + 1
                if want[sid] > t + 1:
                    tiers[t + 1].append(sid)
            pool -= len(group)
        else:
            for sid in rng.sample(group, pool):
                assigned[sid] = t + 1
                winners.add(sid)
            pool = 0
    check_invariants(claims, assigned, capacity, baseline, pool_before, pool)
    return Result(assigned, frozenset(winners), pool_before, pool, max(0, -pool_before))


def check_invariants(claims, assigned, capacity, baseline, pool_before, pool_after):
    total_start = capacity - pool_before
    if sum(assigned.values()) > max(capacity, total_start):
        raise InvariantViolation("round pushed the ceremony further over capacity")
    if pool_after < min(0, pool_before):
        raise InvariantViolation("round handed out tickets while over capacity")
    unmet = []
    for c in claims:
        a = assigned[c.student_id]
        if not (guaranteed(c.assigned, c.requested, baseline) <= a <= c.requested):
            raise InvariantViolation(f"{c.student_id}: {a} outside bounds")
        if a < c.requested:
            unmet.append(a)
    if pool_after > 0 and unmet:
        raise InvariantViolation("tickets left while requests unmet")
    if unmet:
        floor = min(unmet)
        for c in claims:
            a = assigned[c.student_id]
            if a > guaranteed(c.assigned, c.requested, baseline) and a > floor + 1:
                raise InvariantViolation("leveling violated")
