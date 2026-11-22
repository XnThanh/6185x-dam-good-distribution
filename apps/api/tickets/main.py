"""FastAPI app. Interactive docs at http://localhost:8000/docs"""
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from tickets import services
from tickets.settings import settings

pool = AsyncConnectionPool(settings.database_url, open=False, kwargs={"row_factory": dict_row})


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await pool.open()
    yield
    await pool.close()


app = FastAPI(title="Dam Good Distribution API", lifespan=lifespan)


def current_user(x_dev_user: str = Header(description="DEV ONLY: kerberos, e.g. s0001")) -> str:
    """Development login: identity comes from the X-Dev-User header.
    Replace with Atlas/Touchstone token validation before any real deployment (design doc §14)."""
    return x_dev_user


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, services.NotFound):
        return HTTPException(404, str(exc))
    if isinstance(exc, services.Conflict):
        return HTTPException(409, {"code": exc.code, "message": str(exc)})
    return HTTPException(422, str(exc))


class UpdateRequest(BaseModel):
    requested: int = Field(ge=0, le=50)
    version: int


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
            return await services.get_my_request(conn, slug, user)
        except Exception as exc:
            raise _http_error(exc) from exc


@app.put("/api/v1/ceremonies/{slug}/my-request")
async def put_my_request(slug: str, body: UpdateRequest, user: str = Depends(current_user)) -> dict:
    async with pool.connection() as conn:
        try:
            return await services.update_request(conn, slug, user, body.requested, body.version)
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
