from __future__ import annotations
import random
from collections import defaultdict
from dataclasses import dataclass

ALGORITHM_VERSION = "tua-1.0"

@dataclass(frozen=True, slots=True)
class Claim:
    student_id: str
    requested: int
    assigned: int

@dataclass(frozen=True, slots=True)
class Result:
    assigned: dict[str, int]
    lottery_winners: frozenset[str]
    pool_before: int
    pool_after: int

class InvariantViolation(Exception):
    pass

def redistribute(claims: list[Claim], capacity: int, seed: bytes) -> Result:
    rng = random.Random(seed)
    assigned = {c.student_id: min(c.assigned, c.requested) for c in claims}
    want = {c.student_id: c.requested for c in claims}
    pool = capacity - sum(assigned.values())
    if pool < 0:
        raise InvariantViolation(f"over capacity by {-pool}")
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
    check_invariants(claims, assigned, capacity, pool)
    return Result(assigned, frozenset(winners), pool_before, pool)

def check_invariants(claims, assigned, capacity, pool_after):
    if sum(assigned.values()) > capacity:
        raise InvariantViolation("capacity exceeded")
    unmet = []
    for c in claims:
        a = assigned[c.student_id]
        if not (min(c.assigned, c.requested) <= a <= c.requested):
            raise InvariantViolation(f"{c.student_id}: {a} outside bounds")
        if a < c.requested:
            unmet.append(a)
    if pool_after > 0 and unmet:
        raise InvariantViolation("tickets left while requests unmet")
    if unmet:
        floor = min(unmet)
        for c in claims:
            a = assigned[c.student_id]
            if a > min(c.assigned, c.requested) and a > floor + 1:
                raise InvariantViolation("leveling violated")
