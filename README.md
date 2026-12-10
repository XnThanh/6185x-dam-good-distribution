# Dam Good Distribution - Minimizing Ticket Underutilization via Tailored Uniform and Stochastic Allocation

Everything runs locally with Docker. No servers.

## One-time setup

1. Install **Docker Desktop** (Mac/Windows) or Docker Engine + Compose plugin (Linux):
   https://docs.docker.com/get-docker/ — then open it so the Docker engine is running.
2. Check docker works: `docker compose version`
3. From project root, run `cp .env.example .env`

## Start everything

Make sure Docker Engine is running on your device (usually by opening Docker Desktop app). You can check that the engine is running with `docker version` and you should see both a Client and a Server section. Then run the following:

```bash
docker compose up --build        # first time (builds the image, ~1–2 min)
docker compose up                # afterwards
```

Note: You might need to change your settings in Docker Desktop if docker can't run. Open Docker Desktop -> Settings -> Advanced and configure installation of Docker's CLI tools to `/user/local/bin`.

| What                                 | Where                                                  |
| ------------------------------------ | ------------------------------------------------------ |
| API + interactive docs               | http://localhost:8000/docs                             |
| Fake inbox (emails the system sends) | http://localhost:8025                                  |
| Mock Atlas                           | http://localhost:8001/atlas/900000001                  |
| Postgres                             | `localhost:5432`, user `dgd`, password `dgd`, db `dgd` |

Stop with `Ctrl+C`. `docker compose down -v` also wipes the database.

## Load fake students and run a round

In a second terminal, while the stack is running:

```bash
docker compose exec api python -m tickets.cli seed --students 1100     # or add --worst-case  # this resets allocations and everything on your local instance
docker compose exec api python -m tickets.cli summary undergrad-2027   # shows current database status
docker compose exec api python -m tickets.cli run-allocation undergrad-2027 --dry-run  # this doesnt change the database, just a dry run (no writes)
docker compose exec api python -m tickets.cli run-allocation undergrad-2027  # this actually changes the database, and kickstarts the emails, check mailpit for emails
```

### Seat capacity

The venue has `TRUE_CAPACITY` guest seats (11,000, set in `apps/api/globals.py`), which is
fewer than graduates x 4. After `seed`, the CLI prints how the pre-allocation (`min(requested, 4)`
per student) compares to it. Every student is guaranteed `min(requested, 4)`: raising a request
back up to 4 is granted at once even when that puts the ceremony over capacity. `summary`
then shows `over_capacity > 0`; tickets released later pay that off first, and rounds only hand
out extra tickets once `pool > 0`. After changing `TRUE_CAPACITY`, reseed.

Or ask the **worker** to do the round (the same path the nightly job uses):

```bash
docker compose exec worker procrastinate --app=tickets.jobs.app defer run_allocation '{"ceremony_slug": "undergrad-2027"}'
docker compose logs -f worker      # watch it run; emails then appear at localhost:8025 within a minute
```

To see the nightly schedule fire without waiting for 3 AM, set `ALLOCATION_CRON=* * * * *`
in `.env` and run `docker compose up -d worker` to restart it.

## Simulations

A **workflow** is one set of simulation settings (graduate count, how many students change
their request and how, and so on). Each run simulates the whole redistribution window in memory:
day 0 is the degree-application deadline and the first allocation; each of the following days,
some students change their request and one allocation round runs at the end of the day. It uses
the same allocation code as the real system, but never touches the ticket tables.

Workflow files live in `apps/api/workflows/`; `sweep.toml`'s comments explain every setting. Any
setting can be listed under `[sweep]`; each combination becomes its own workflow.

| File | What it varies (7 graduate counts each, 1,100 to 4,000) |
|---|---|
| `sweep_raise6.toml` | Nothing: the **center point** (15% of graduates raise, 15% cut, mix 15/60/25, raises up to +6 weighted) |
| `study_supply_demand.toml` | `percent_raise` x `percent_cut`, each 5 / 15 / 30% (9 settings) |
| `study_start_mix.toml` | Degree-app mix: 15/60/25, 5/70/25, 25/50/25, 15/70/15, 15/45/40 |
| `sweep.toml` | Raises up to +3 with equal chances instead of +6 weighted |

`runs` is how many runs each workflow should have in total: `simulate` only runs the ones that
are missing. A workflow in several files (like the center point) is run once, and rerunning
after an interruption picks up where it stopped.

Every run also records a **control**: the same final requests with no redistribution, only the
4-ticket guarantee (`control_unfulfilled_tickets`, `control_students_unfulfilled`). The gap between
`control_unfulfilled_tickets` and `unfulfilled_tickets` is what the system recovered, and always
equals `tickets_above_baseline`.

```bash
docker compose exec api python -m tickets.cli simulate workflows/sweep_raise6.toml workflows/study_supply_demand.toml workflows/study_start_mix.toml workflows/sweep.toml   # the whole study (~10 min)
docker compose exec api python -m tickets.cli simulate workflows/sweep.toml --runs 100   # top every workflow up to 100 runs
docker compose exec api python -m tickets.cli sim-export results.csv              # mean + sd per workflow
docker compose exec api python -m tickets.cli sim-export runs.csv --raw           # one row per run
docker compose exec api python -m tickets.cli sim-replay 42                       # rerun sim_results row 42
```

Results are kept in Postgres: `sim_workflows` (one row per set of settings), `sim_results`
(one row per run, with its seed) and the `sim_summary` view (mean and standard deviation per
workflow). CSV exports land in
`apps/api/` on your machine. Changing `TRUE_CAPACITY`, the baseline or the allocation code starts
new workflows rather than mixing results.

## To view the database

go to http://localhost:8080/ and use the following login:

Server: postgres  
Username: dgd  
Password: dgd  
Databse: dgd

## Try the API as a student

In http://localhost:8000/docs, every student endpoint takes an `X-Dev-Student-Id` header:
use any seeded 9-digit student ID, e.g. `900000001`. (Dev-only login; real auth comes from Atlas.)

The React app logs in as **Tim Beaver**, student `900000000` (kerb `timbeaver`). His profile lives in
`TIM_BEAVER` in `apps/api/globals.py`; mock Atlas returns it, and `seed` always gives him
`TIM_BEAVER_REQUESTED` tickets (4) so the demo starts the same way every time.

1. `GET /api/v1/ceremonies/undergrad-2027/my-request` — note the `version`; the response also indicates whether QR codes are available
2. `PUT` the same path with `{"requested": 7, "version": <that version>}` — status becomes `pending`
3. `POST /admin/v1/ceremonies/undergrad-2027/runs` with `{}` — then GET again
4. `GET /api/v1/ceremonies/undergrad-2027/my-tickets` — returns ticket numbers without QR images
5. `GET /api/v1/ceremonies/undergrad-2027/my-tickets/qr-codes` — returns QR images starting Monday, May 24, 2027 (America/New_York). The Commencement app displays them there.
6. On the QR release date, the worker queues an email for each student with assigned tickets, notifying them that their codes are available in the Commencement app. The email is sent to the student's `kerb@mit.edu` address.

The Mock Atlas also exposes the report's ticket request calls (http://localhost:8001/docs).
Like the real degree application would, they don't store anything in Atlas: they forward
to our API's `/internal/v1/ceremonies/{slug}/requests/{student_id}` routes, so the request
lands in our database and the allocation rounds see it.

1. `GET /atlas/request-ticket?student_id=900000001` or with `X-Dev-Student-Id: 900000001`
2. `POST /atlas/request-ticket` with `{"student_id":"900000001","requested":7}`
   (a new student ID, e.g. `900005000`, is created with the baseline 4 tickets)

Both take an optional `ceremony` (default `undergrad-2027`). `/internal` routes require the
`X-Service-Token` header (`INTERNAL_API_TOKEN`, default `dev-internal-token`).

## Tests

```bash
docker compose run --rm api pytest
```

## Resetting database after scheme change

`schema.sql` only creates tables that don't exist yet, so after a schema change wipe the old data and start fresh:

```bash
docker compose down -v
docker compose up --build
docker compose exec api python -m tickets.cli seed --students 1100
```

## Day-to-day

- Python edits under `apps/api/tickets/` apply automatically (the API reloads).
  Restart the worker to pick up job changes: `docker compose restart worker`
- Changed `requirements.txt`? Rebuild: `docker compose up --build`
- Look at the database: `docker compose exec postgres psql -U dgd`

## Run the React frontend

From the repository root, start the stack with the web profile enabled:

```bash
docker compose --profile web up --build
```

This starts the API and its dependencies as well as the Vite frontend. Open
[http://localhost:5173](http://localhost:5173) in your browser and leave the
command running while you use the app. Vite forwards `/api` requests to the
`api` service inside Docker. Press `Ctrl+C` to stop the stack.

## Layout

```
docker-compose.yml        all services
.env.example              settings (copy to .env)
apps/api/Dockerfile       one image used by api, worker, migrate, mock-atlas
apps/api/tickets/
  domain/allocation.py    the allocation algorithm (pure, no database)
  services.py             database operations: edits, rounds, email outbox
  jobs.py                 worker jobs: nightly round, manual round, email
  main.py                 FastAPI routes
  cli.py                  migrate / seed / run-allocation / summary
  mock_atlas.py           fake Atlas student API
  schema.sql              tables
apps/api/tests/           pytest
apps/web/src/
  App.tsx                 page routing
  AtlasHome.tsx / AtlasHome.css
  DegreeApplication.tsx / DegreeApplication.css
  Commencement.tsx / Commencement.css
  TicketRedistribution.tsx / TicketRedistribution.css
  styles.css              shared browser reset and layout styles
```
