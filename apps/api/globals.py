"""Project-wide values to tweak in development and simulations.

Change a value here and every part of the backend that uses it follows.
"""

# --- Ticket policy -------------------------------------------------------------

# Guest tickets every graduating student is guaranteed.
# `cli seed` writes this into each ceremony it creates; after changing it, reseed.
BASELINE_TICKETS = 4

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
