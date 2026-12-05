"""Stand-in for Atlas (the report's MockAPI, §4.4.2).

Fake students have student IDs 900000000, 900000001, ... and kerbs s0000, s0001, ...
except 900000000, which is Tim Beaver (globals.TIM_BEAVER), the student the mock UI logs in as.
Students are identified by student ID (the primary key in the report's schema).

Atlas owns student data; our service owns ticket requests. So the request-ticket calls
below don't store anything here: like the real degree application would, they forward
to our API's /internal routes, which write to the database the allocation rounds use.
"""
import random
from collections.abc import Generator
from contextlib import contextmanager

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from globals import ARM_ELIGIBLE_RATE, BASELINE_TICKETS, RANDOM_SEED, DEFAULT_CEREMONY, TIM_BEAVER
from tickets.settings import settings

app = FastAPI(title="Mock Atlas")

class TicketRequestPayload(BaseModel):
    student_id: str = Field(description="9-digit student ID, for example 900000001")
    requested: int = Field(default=BASELINE_TICKETS, ge=0, le=50)
    ceremony: str = Field(default=DEFAULT_CEREMONY)


def resolve_student(student_id: str) -> dict:
    if not (len(student_id) == 9 and student_id.isdigit() and student_id.startswith("9")):
        raise HTTPException(404, "unknown student")

    i = int(student_id[1:])
    if f"9{i:08d}" == TIM_BEAVER["student_id"]:
        return dict(TIM_BEAVER)
    return {
        "student_id": f"9{i:08d}",
        "student_kerb": f"s{i:04d}",
        "display_name": f"Student {i:04d}",
        "email": f"s{i:04d}@mit.edu",
        # Same answer for a student every time, and about ARM_ELIGIBLE_RATE of students overall.
        "arm_eligible": random.Random(f"arm:{RANDOM_SEED}:{i}").random() < ARM_ELIGIBLE_RATE,
    }


# ------------------------------------------------------------------ calls to our API

@contextmanager
def api_client() -> Generator[httpx.Client, None, None]:
    """HTTP client for our API (tests swap this for an in-process client)."""
    with httpx.Client(base_url=settings.api_url, timeout=10) as client:
        yield client


def _service_headers() -> dict:
    return {"X-Service-Token": settings.internal_api_token}


def _forward(resp: httpx.Response) -> dict:
    """Pass our API's answer (or its error) straight back to the caller."""
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        raise HTTPException(resp.status_code, detail)
    return resp.json()


# ------------------------------------------------------------------ routes

@app.get("/atlas/request-ticket")
def get_ticket_request(
    student_id: str | None = None,
    ceremony: str = DEFAULT_CEREMONY,
    x_dev_student_id: str | None = Header(default=None, alias="X-Dev-Student-Id"),
) -> dict:
    """Atlas showing a student's current request and allocation (read from our API)."""
    resolved = student_id or x_dev_student_id
    if not resolved:
        raise HTTPException(422, "student_id is required")
    student = resolve_student(resolved)
    with api_client() as api:
        return _forward(api.get(
            f"/internal/v1/ceremonies/{ceremony}/requests/{student['student_id']}",
            headers=_service_headers(),
        ))


@app.post("/atlas/request-ticket")
def post_ticket_request(payload: TicketRequestPayload) -> dict:
    """A student submits the degree application: forward their number to our API."""
    student = resolve_student(payload.student_id)
    with api_client() as api:
        return _forward(api.put(
            f"/internal/v1/ceremonies/{payload.ceremony}/requests/{student['student_id']}",
            json={"student": student, "requested": payload.requested},
            headers=_service_headers(),
        ))


@app.get("/atlas/{student_id}")
def get_student(student_id: str) -> dict:
    return resolve_student(student_id)
