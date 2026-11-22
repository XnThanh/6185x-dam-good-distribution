"""Pure allocation tests: no database needed.  Run: pytest tests/test_allocation.py"""
import random
import secrets

from tickets.domain.allocation import Claim, redistribute


def test_report_figure_7():
    # 12 seats; student 1 wants 5, students 2 and 3 donate one each.
    res = redistribute([Claim("1", 5, 4), Claim("2", 3, 4), Claim("3", 3, 4)], 12, b"seed")
    assert res.assigned == {"1": 5, "2": 3, "3": 3}
    assert res.pool_after == 1


def test_lottery_when_pool_smaller_than_tier():
    claims = [Claim(str(i), 5, 4) for i in range(10)] + [Claim("d", 1, 4)]
    res = redistribute(claims, 44, b"seed")   # 3 released tickets, 10 students want one
    assert sum(1 for i in range(10) if res.assigned[str(i)] == 5) == 3
    assert len(res.lottery_winners) == 3


def test_random_invariants():
    # redistribute() itself raises InvariantViolation if any invariant breaks.
    rng = random.Random(1)
    for _ in range(2000):
        claims = []
        for i in range(rng.randint(1, 60)):
            req = rng.randint(0, 10)
            claims.append(Claim(f"s{i}", req, min(req, rng.choice([4, 4, 4, rng.randint(0, 8)]))))
        cap = sum(c.assigned for c in claims) + rng.randint(0, 30)
        seed = secrets.token_bytes(32)
        assert redistribute(claims, cap, seed) == redistribute(claims, cap, seed)  # deterministic
