"""Pure allocation tests: no database needed.  Run: pytest tests/test_allocation.py"""
import random
import secrets

from tickets.domain.allocation import Claim, guaranteed, redistribute

B = 4   # baseline guarantee


def test_report_figure_7():
    # 12 seats; student 1 wants 5, students 2 and 3 donate one each.
    res = redistribute([Claim("1", 5, 4), Claim("2", 3, 4), Claim("3", 3, 4)], 12, b"seed", B)
    assert res.assigned == {"1": 5, "2": 3, "3": 3}
    assert res.pool_after == 1
    assert res.over_capacity == 0


def test_lottery_when_pool_smaller_than_tier():
    claims = [Claim(str(i), 5, 4) for i in range(10)] + [Claim("d", 1, 4)]
    res = redistribute(claims, 44, b"seed", B)   # 3 released tickets, 10 students want one
    assert sum(1 for i in range(10) if res.assigned[str(i)] == 5) == 3
    assert len(res.lottery_winners) == 3


def test_guaranteed():
    assert guaranteed(4, 2, B) == 2      # lowering releases at once
    assert guaranteed(2, 4, B) == 4      # raising back up to the baseline is granted at once
    assert guaranteed(2, 7, B) == 4      # ...but only up to the baseline
    assert guaranteed(6, 7, B) == 6      # extras already won are kept
    assert guaranteed(6, 5, B) == 5
    assert guaranteed(0, 0, B) == 0


def test_preallocation_over_capacity_hands_out_nothing():
    # Pre-allocation alone (3 x 4 = 12) is over the 10 seats: no error, no extras.
    claims = [Claim(str(i), 6, 4) for i in range(3)]
    res = redistribute(claims, 10, b"seed", B)
    assert res.assigned == {"0": 4, "1": 4, "2": 4}
    assert res.pool_before == res.pool_after == -2
    assert res.over_capacity == 2
    assert not res.lottery_winners


def test_student_x_overage_is_paid_off_before_tickets_are_reallocated():
    """Student X asked for 2 at the deadline, then raises to 4 while no seats are free."""
    capacity = 10
    requested = {"A": 6, "B": 4, "X": 2}
    held = {"A": 4, "B": 4, "X": 2}           # pre-allocation fills all 10 seats

    def change(sid, n):                        # a student edit (services.update_request)
        requested[sid] = n
        held[sid] = guaranteed(held[sid], n, B)

    def round_():                              # an allocation round (services.run_allocation)
        res = redistribute([Claim(s, requested[s], held[s]) for s in held], capacity, b"seed", B)
        held.update(res.assigned)
        return res

    change("X", 4)
    assert held["X"] == 4                      # topped up at once, guarantee honoured
    res = round_()
    assert res.over_capacity == 2 and held["A"] == 4   # 2 over capacity: A gets nothing

    change("B", 3)                             # first released ticket is destroyed
    assert round_().over_capacity == 1 and held["A"] == 4
    change("B", 2)                             # second released ticket is destroyed
    res = round_()
    assert res.over_capacity == 0 and res.pool_before == 0 and held["A"] == 4
    change("B", 1)                             # third one is reallocated
    res = round_()
    assert held["A"] == 5 and res.pool_after == 0
    assert sum(held.values()) == capacity


def test_overage_left_at_freeze_stays():
    # Requests freeze while 1 ticket over capacity: rounds keep everyone's tickets as they are.
    claims = [Claim("x", 4, 4), Claim("y", 4, 4), Claim("z", 8, 4)]
    res = redistribute(claims, 11, b"seed", B)
    assert res.assigned == {"x": 4, "y": 4, "z": 4}
    assert res.pool_after == -1


def test_random_invariants():
    # redistribute() itself raises InvariantViolation if any invariant breaks.
    rng = random.Random(1)
    for _ in range(2000):
        claims = []
        for i in range(rng.randint(1, 60)):
            req = rng.randint(0, 10)
            claims.append(Claim(f"s{i}", req, min(req, rng.choice([4, 4, 4, rng.randint(0, 8)]))))
        # Capacity anywhere from 15 seats over-booked to 30 seats spare.
        cap = max(0, sum(guaranteed(c.assigned, c.requested, B) for c in claims) + rng.randint(-15, 30))
        seed = secrets.token_bytes(32)
        res = redistribute(claims, cap, seed, B)
        assert res == redistribute(claims, cap, seed, B)  # deterministic
        if res.pool_before <= 0:
            assert res.pool_after == res.pool_before     # nothing handed out while over capacity
