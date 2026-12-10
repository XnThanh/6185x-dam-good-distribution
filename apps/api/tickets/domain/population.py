"""What students ask for on the degree application (shared by `cli seed` and the simulator)."""
from __future__ import annotations

import random

# Default mix: % of students asking for fewer than the baseline, exactly the baseline, more.
START_BELOW = 15
START_AT = 60
START_ABOVE = 25


def draw_request(rng: random.Random, baseline: int,
                 below: int = START_BELOW, at: int = START_AT) -> int:
    """One student's degree-application request.

    below% ask for 1..baseline-1 (donors), at% ask for exactly the baseline, and the rest
    ask for baseline+1..baseline+4 (more often +1 or +2 than +3 or +4).
    """
    x = rng.random()
    if x < below / 100:
        return rng.choice(list(range(1, baseline)) or [0])
    if x < (below + at) / 100:
        return baseline
    return rng.choice([baseline + 1, baseline + 1, baseline + 2, baseline + 2, baseline + 3, baseline + 4])
