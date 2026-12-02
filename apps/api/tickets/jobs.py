"""Background jobs, run by:  procrastinate --app=tickets.jobs.app worker"""
from procrastinate import App, PsycopgConnector

from tickets import services
from tickets.settings import settings

app = App(connector=PsycopgConnector(conninfo=settings.database_url))


@app.task(name="run_allocation", queue="allocation", lock="allocation")
async def run_allocation_task(ceremony_slug: str, kind: str = "manual") -> None:
    """Run one round now. Trigger by hand with:
    procrastinate --app=tickets.jobs.app defer run_allocation '{"ceremony_slug": "undergrad-2027"}'
    """
    async with await services.connect() as conn:
        result = await services.run_allocation(conn, ceremony_slug, kind=kind)
    print(f"allocation round: {result}")


@app.periodic(cron=settings.allocation_cron, periodic_id="nightly-round", tzinfo=settings.timezone)
@app.task(name="nightly_round", queue="allocation", lock="allocation")
async def nightly_round(timestamp: int) -> None:
    """Fires on ALLOCATION_CRON (default 03:00 ET). Does nothing outside the redistribution window."""
    async with await services.connect() as conn:
        for slug in await services.redistributing_ceremonies(conn):
            result = await services.run_allocation(conn, slug, kind="scheduled")
            print(f"nightly round: {result}")


@app.periodic(cron="* * * * *", periodic_id="outbox")
@app.task(name="deliver_outbox", queueing_lock="deliver_outbox")
async def deliver_outbox(timestamp: int) -> None:
    async with await services.connect() as conn:
        queued = await services.queue_qr_release_notifications(conn)
        sent = await services.deliver_outbox(conn)
    if queued:
        print(f"queued {queued} QR-code release emails")
    if sent:
        print(f"sent {sent} emails")
