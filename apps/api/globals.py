"""Project-wide values to tweak in development and simulations.

Change a value here and every part of the backend that uses it follows.
"""

# --- Ticket policy -------------------------------------------------------------

# Guest tickets every graduating student is guaranteed.
# `cli seed` writes this into each ceremony it creates; after changing it, reseed.
BASELINE_TICKETS = 4

# Guest seats the venue actually has for the ceremony. This is NOT graduates x BASELINE_TICKETS:
# that number overbooks, since not every graduate invites 4 guests. Rounds only hand out
# tickets above the baseline while the total assigned is below this number.
# `cli seed` writes this into each ceremony it creates; after changing it, reseed.
TRUE_CAPACITY = 11_000

# Most guest tickets a student may request. `cli seed` writes this into each ceremony.
MAX_REQUEST = 10

# --- Demo student --------------------------------------------------------------

# The student the mock UI is logged in as (apps/web hardcodes this ID and name).
# Mock Atlas returns this profile for his ID, and `cli seed` gives him a fixed request instead
# of a random one, so the demo starts the same way every time. He is also student 0 of every
# seeded population, including simulations.
TIM_BEAVER = {
    "student_id": "900000000",
    "student_kerb": "timbeaver",
    "display_name": "Tim Beaver",
    "email": "timbeaver@mit.edu",
    "arm_eligible": False,
}
# Guest tickets Tim asks for on the degree application (what `cli seed` gives him).
TIM_BEAVER_REQUESTED = 4

# --- Fake data (mock Atlas and `cli seed`) --------------------------------------

# Share of fake students in the ARM Coalition (eligible for the fee subsidy).
ARM_ELIGIBLE_RATE = 1 / 7          # about 14%

# Number of students `cli seed` creates when --students isn't given.
DEFAULT_STUDENT_COUNT = 1100

# The default ceremony to use when none is specified.
DEFAULT_CEREMONY = "undergrad-2027"

# Seed for all fake-data randomness, so runs are reproducible. Change it for a
# different (but still reproducible) population.
RANDOM_SEED = 42
