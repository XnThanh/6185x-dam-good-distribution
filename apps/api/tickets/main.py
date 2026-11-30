"""FastAPI app. Interactive docs at http://localhost:8000/docs"""
import secrets
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from tickets import services
from tickets.qr_codes import to_data_uri
from tickets.settings import settings

pool: AsyncConnectionPool  # created fresh each time the app starts (see lifespan)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global pool
    pool = AsyncConnectionPool(settings.database_url, open=False, kwargs={"row_factory": dict_row})
    await pool.open()
    yield
    await pool.close()


app = FastAPI(title="Dam Good Distribution API", lifespan=lifespan)


def current_user(
    x_dev_student_id: str = Header(description="DEV ONLY: 9-digit student ID, e.g. 900000001"),
) -> str:
    """Development login: the student ID comes from the X-Dev-Student-Id header.
    Replace with Atlas/Touchstone token validation before any real deployment (design doc §14)."""
    if not (len(x_dev_student_id) == 9 and x_dev_student_id.isdigit()):
        raise HTTPException(401, "X-Dev-Student-Id must be a 9-digit student ID")
    return x_dev_student_id


def internal_caller(x_service_token: str = Header(description="Shared secret for service-to-service calls")) -> None:
    """Only trusted services (Atlas) may call /internal routes."""
    if not secrets.compare_digest(x_service_token, settings.internal_api_token):
        raise HTTPException(401, "invalid service token")


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, services.NotFound):
        return HTTPException(404, str(exc))
    if isinstance(exc, services.Conflict):
        return HTTPException(409, {"code": exc.code, "message": str(exc)})
    return HTTPException(422, str(exc))


class UpdateRequest(BaseModel):
    requested: int = Field(ge=0, le=50)
    version: int


class AtlasStudent(BaseModel):
    student_id: str = Field(pattern=r"^\d{9}$")
    student_kerb: str
    display_name: str
    email: str
    arm_eligible: bool = False


class DegreeAppSubmission(BaseModel):
    student: AtlasStudent
    requested: int = Field(ge=0, le=50)


class RunRequest(BaseModel):
    dry_run: bool = False


@app.get("/health")
async def health() -> dict:
    async with pool.connection() as conn:
        await conn.execute("SELECT 1")
    return {"ok": True}


@app.get("/api/v1/me")
async def me(user: str = Depends(current_user)) -> dict:
    async with httpx.AsyncClient(base_url=settings.atlas_url, timeout=5) as client:
        resp = await client.get(f"/atlas/{user}")
    if resp.status_code != 200:
        raise HTTPException(resp.status_code, "Atlas lookup failed")
    return resp.json()


@app.get("/api/v1/ceremonies/{slug}/my-request")
async def get_my_request(slug: str, user: str = Depends(current_user)) -> dict:
    async with pool.connection() as conn:
        try:
            request = await services.get_my_request(conn, slug, user)
        except Exception as exc:
            raise _http_error(exc) from exc
    request["qr_codes_available"] = services.qr_codes_available()
    request["qr_codes_available_on"] = services.QR_CODES_AVAILABLE_ON.isoformat()
    return request


@app.get("/api/v1/ceremonies/{slug}/my-tickets")
async def get_my_tickets(slug: str, user: str = Depends(current_user)) -> dict:
    async with pool.connection() as conn:
        try:
            request = await services.get_my_request(conn, slug, user)
        except Exception as exc:
            raise _http_error(exc) from exc
    return {
        "tickets": [{"number": number} for number in range(1, request["assigned"] + 1)]
    }


@app.get("/api/v1/ceremonies/{slug}/my-tickets/qr-codes")
async def get_my_ticket_qr_codes(slug: str, user: str = Depends(current_user)) -> dict:
    if not services.qr_codes_available():
        raise HTTPException(
            409,
            f"Guest ticket QR codes are available only on {services.QR_CODES_AVAILABLE_ON.isoformat()}.",
        )
    async with pool.connection() as conn:
        try:
            tickets = await services.get_my_tickets(conn, slug, user)
        except services.NotFound as exc:
            raise HTTPException(404, str(exc)) from exc
    return {
        "tickets": [
            {"number": number, "qr_code": to_data_uri(ticket["token"])}
            for number, ticket in enumerate(tickets, start=1)
        ]
    }


@app.put("/api/v1/ceremonies/{slug}/my-request")
async def put_my_request(slug: str, body: UpdateRequest, user: str = Depends(current_user)) -> dict:
    async with pool.connection() as conn:
        try:
            return await services.update_request(conn, slug, user, body.requested, body.version)
        except Exception as exc:
            raise _http_error(exc) from exc


@app.put("/internal/v1/ceremonies/{slug}/requests/{student_id}", dependencies=[Depends(internal_caller)])
async def internal_submit_request(slug: str, student_id: str, body: DegreeAppSubmission) -> dict:
    """Called by Atlas when a student submits (or resubmits) the degree application."""
    if body.student.student_id != student_id:
        raise HTTPException(422, "student_id in the path and body must match")
    async with pool.connection() as conn:
        try:
            return await services.submit_from_degree_app(
                conn, slug, body.student.model_dump(), body.requested)
        except Exception as exc:
            raise _http_error(exc) from exc


@app.get("/internal/v1/ceremonies/{slug}/requests/{student_id}", dependencies=[Depends(internal_caller)])
async def internal_get_request(slug: str, student_id: str) -> dict:
    """Lets Atlas show a student's request and allocation in its own pages."""
    async with pool.connection() as conn:
        try:
            return await services.get_my_request(conn, slug, student_id)
        except Exception as exc:
            raise _http_error(exc) from exc


@app.get("/admin/v1/ceremonies/{slug}/summary")
async def admin_summary(slug: str) -> dict:
    async with pool.connection() as conn:
        try:
            return await services.summary(conn, slug)
        except Exception as exc:
            raise _http_error(exc) from exc


@app.post("/admin/v1/ceremonies/{slug}/runs")
async def admin_run(slug: str, body: RunRequest) -> dict:
    """Run a round immediately (no auth in dev). dry_run previews without writing."""
    async with pool.connection() as conn:
        try:
            return await services.run_allocation(conn, slug, kind="manual", dry_run=body.dry_run)
        except Exception as exc:
            raise _http_error(exc) from exc
