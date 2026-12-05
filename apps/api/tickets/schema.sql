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
