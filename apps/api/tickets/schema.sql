-- Starter schema (subset of design doc §5). Safe to run repeatedly.
-- Move to Alembic migrations once the schema starts changing.

CREATE TABLE IF NOT EXISTS ceremonies (
  id                    SMALLSERIAL PRIMARY KEY,
  slug                  TEXT UNIQUE NOT NULL,
  name                  TEXT NOT NULL,
  baseline_per_student  SMALLINT NOT NULL DEFAULT 4,   -- cli seed sets this from globals.BASELINE_TICKETS
  max_request           SMALLINT NOT NULL DEFAULT 10,
  capacity              INT NOT NULL,                  -- true seat capacity; cli seed sets this from globals.TRUE_CAPACITY
  freeze_at             TIMESTAMPTZ NOT NULL,
  status                TEXT NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','collecting','redistributing','frozen','issued','closed'))
);

CREATE TABLE IF NOT EXISTS students (
  student_id        CHAR(9) PRIMARY KEY,
  student_kerb  TEXT UNIQUE NOT NULL,                  -- secondary key (report table b)
  display_name  TEXT NOT NULL,
  email         TEXT NOT NULL,
  arm_eligible  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS ticket_requests (
  ceremony_id    SMALLINT NOT NULL REFERENCES ceremonies(id),
  student_id         CHAR(9)  NOT NULL REFERENCES students(student_id),
  num_requested  SMALLINT NOT NULL,
  num_assigned   SMALLINT NOT NULL,
  active         BOOLEAN  NOT NULL DEFAULT TRUE,
  version        INT      NOT NULL DEFAULT 0,
  last_run_id    BIGINT,
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (ceremony_id, student_id),
  CHECK (num_requested BETWEEN 0 AND 50),
  CHECK (num_assigned >= 0 AND num_assigned <= num_requested),
  CHECK (active OR num_assigned = 0)
);

CREATE TABLE IF NOT EXISTS guest_tickets (
  id            BIGSERIAL PRIMARY KEY,
  ceremony_id   SMALLINT NOT NULL,
  student_id    CHAR(9) NOT NULL,
  token         TEXT NOT NULL UNIQUE,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (ceremony_id, student_id)
    REFERENCES ticket_requests (ceremony_id, student_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS request_events (
  id             BIGSERIAL PRIMARY KEY,
  ceremony_id    SMALLINT NOT NULL,
  student_id         CHAR(9)  NOT NULL,
  old_requested  SMALLINT,
  new_requested  SMALLINT NOT NULL,
  source         TEXT NOT NULL,
  actor          TEXT NOT NULL,                        -- student_id (or admin) who made the change
  at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS allocation_runs (
  id                 BIGSERIAL PRIMARY KEY,
  ceremony_id        SMALLINT NOT NULL REFERENCES ceremonies(id),
  kind               TEXT NOT NULL,
  algorithm_version  TEXT NOT NULL,
  rng_seed           BYTEA NOT NULL,
  capacity           INT NOT NULL,
  pool_before        INT NOT NULL,
  pool_after         INT NOT NULL,
  students_changed   INT NOT NULL,
  started_at         TIMESTAMPTZ NOT NULL,
  finished_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS allocation_changes (
  run_id        BIGINT  NOT NULL REFERENCES allocation_runs(id),
  student_id        CHAR(9) NOT NULL,
  old_assigned  SMALLINT NOT NULL,
  new_assigned  SMALLINT NOT NULL,
  via_lottery   BOOLEAN NOT NULL,
  PRIMARY KEY (run_id, student_id)
);

CREATE TABLE IF NOT EXISTS outbox (
  id               BIGSERIAL PRIMARY KEY,
  topic            TEXT NOT NULL,
  idempotency_key  TEXT UNIQUE NOT NULL,
  payload          JSONB NOT NULL,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  sent_at          TIMESTAMPTZ,
  attempts         INT NOT NULL DEFAULT 0,
  last_error       TEXT
);

-- ---------------------------------------------------------------- simulations (tickets.simulation)
-- One row per distinct set of simulation settings (a "workflow"). settings_hash covers the
-- workflow plus capacity, baseline, max_request, Tim's request and the algorithm/simulation
-- versions, so running the same workflow again adds runs to the same row.
CREATE TABLE IF NOT EXISTS sim_workflows (
  id                 BIGSERIAL PRIMARY KEY,
  settings_hash      TEXT UNIQUE NOT NULL,
  graduates          INT NOT NULL,
  num_days           INT NOT NULL,
  percent_raise      SMALLINT,              -- % of graduates who raise their request after day 0 (sim-1.2+)
  percent_cut        SMALLINT,              -- % of graduates who lower it (sim-1.2+)
  activity           SMALLINT NOT NULL,     -- % of graduates who change their request after day 0
  day_activity       SMALLINT NOT NULL,     -- most % of graduates who change on one day
  percent_increase   SMALLINT,              -- sim-1.0/1.1 only: % of changers who raise
  percent_decrease   SMALLINT,              -- sim-1.0/1.1 only: % of changers who lower
  max_increase       SMALLINT NOT NULL,
  increase_weights   SMALLINT[],            -- % per raise size +1..+max_increase; NULL = equal
  max_decrease       SMALLINT NOT NULL,
  start_below        SMALLINT NOT NULL,     -- degree-app mix: % asking for < baseline
  start_at           SMALLINT NOT NULL,     -- % asking for exactly the baseline
  start_above        SMALLINT NOT NULL,     -- % asking for more
  capacity           INT NOT NULL,
  baseline           SMALLINT NOT NULL,
  max_request        SMALLINT NOT NULL,
  algorithm_version  TEXT NOT NULL,
  sim_version        TEXT NOT NULL,
  settings           JSONB NOT NULL,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per simulated run. Metrics are taken at close (after the last day's round).
CREATE TABLE IF NOT EXISTS sim_results (
  id                     BIGSERIAL PRIMARY KEY,
  workflow_id            BIGINT NOT NULL REFERENCES sim_workflows(id),
  seed                   BIGINT NOT NULL,   -- replay: python -m tickets.cli sim-replay <id>
  tickets_requested      INT NOT NULL,
  tickets_allocated      INT NOT NULL,
  unfulfilled_tickets    INT NOT NULL,
  students_fulfilled     INT NOT NULL,
  students_unfulfilled   INT NOT NULL,
  tickets_above_baseline INT NOT NULL,
  over_capacity_day0     INT NOT NULL,
  over_capacity_final    INT NOT NULL,
  students_changed       INT NOT NULL,
  active_days            INT NOT NULL,
  -- Control: same final requests, only the 4-ticket guarantee (sim-1.1+; empty for sim-1.0 runs)
  control_unfulfilled_tickets  INT,
  control_students_unfulfilled INT,
  duration_ms            INT NOT NULL,
  created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sim_results_workflow ON sim_results (workflow_id);

-- Upgrades for databases created by earlier versions (no-ops on a fresh database).
DROP VIEW IF EXISTS sim_summary;
ALTER TABLE sim_workflows ADD COLUMN IF NOT EXISTS increase_weights SMALLINT[];
ALTER TABLE sim_workflows ADD COLUMN IF NOT EXISTS percent_raise SMALLINT;
ALTER TABLE sim_workflows ADD COLUMN IF NOT EXISTS percent_cut SMALLINT;
ALTER TABLE sim_workflows ALTER COLUMN percent_increase DROP NOT NULL;
ALTER TABLE sim_workflows ALTER COLUMN percent_decrease DROP NOT NULL;
ALTER TABLE sim_results ADD COLUMN IF NOT EXISTS control_unfulfilled_tickets INT;
ALTER TABLE sim_results ADD COLUMN IF NOT EXISTS control_students_unfulfilled INT;

-- Mean and standard deviation of every metric, per workflow. Rebuilt on every `migrate`.
CREATE VIEW sim_summary AS
SELECT w.id AS workflow_id, w.sim_version, w.graduates, w.num_days,
       w.percent_raise, w.percent_cut, w.activity, w.day_activity,
       w.max_increase, w.increase_weights, w.max_decrease,
       w.start_below, w.start_at, w.start_above, w.capacity, w.baseline,
       w.percent_increase, w.percent_decrease,
       count(r.id) AS runs,
       round(avg(r.tickets_requested), 2) AS tickets_requested_mean, round(stddev_samp(r.tickets_requested), 2) AS tickets_requested_sd,
       round(avg(r.tickets_allocated), 2) AS tickets_allocated_mean, round(stddev_samp(r.tickets_allocated), 2) AS tickets_allocated_sd,
       round(avg(r.unfulfilled_tickets), 2) AS unfulfilled_tickets_mean, round(stddev_samp(r.unfulfilled_tickets), 2) AS unfulfilled_tickets_sd,
       round(avg(r.students_fulfilled), 2) AS students_fulfilled_mean, round(stddev_samp(r.students_fulfilled), 2) AS students_fulfilled_sd,
       round(avg(r.students_unfulfilled), 2) AS students_unfulfilled_mean, round(stddev_samp(r.students_unfulfilled), 2) AS students_unfulfilled_sd,
       round(avg(r.tickets_above_baseline), 2) AS tickets_above_baseline_mean, round(stddev_samp(r.tickets_above_baseline), 2) AS tickets_above_baseline_sd,
       round(avg(r.control_unfulfilled_tickets), 2) AS control_unfulfilled_tickets_mean, round(stddev_samp(r.control_unfulfilled_tickets), 2) AS control_unfulfilled_tickets_sd,
       round(avg(r.control_students_unfulfilled), 2) AS control_students_unfulfilled_mean, round(stddev_samp(r.control_students_unfulfilled), 2) AS control_students_unfulfilled_sd,
       round(avg(r.over_capacity_day0), 2) AS over_capacity_day0_mean, round(stddev_samp(r.over_capacity_day0), 2) AS over_capacity_day0_sd,
       round(avg(r.over_capacity_final), 2) AS over_capacity_final_mean, round(stddev_samp(r.over_capacity_final), 2) AS over_capacity_final_sd,
       round(avg(r.students_changed), 2) AS students_changed_mean, round(stddev_samp(r.students_changed), 2) AS students_changed_sd,
       round(avg(r.active_days), 2) AS active_days_mean, round(stddev_samp(r.active_days), 2) AS active_days_sd
FROM sim_workflows w LEFT JOIN sim_results r ON r.workflow_id = w.id
GROUP BY w.id;
