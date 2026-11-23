"""Stand-in for Atlas's student API (the report's MockAPI, §4.4.2).

Fake students are kerberos s0000, s0001, ... with MIT IDs 900000000, 900000001, ...
"""
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Mock Atlas")

ticket_requests: dict[str, dict] = {}


class TicketRequestPayload(BaseModel):
    user_id: str = Field(description="Kerberos (for example s0001) or MIT ID")
    requested: int = Field(default=4, ge=0, le=50)


def fake_student(i: int) -> dict:
    return {
        "mit_id": f"9{i:08d}",
        "kerberos": f"s{i:04d}",
        "display_name": f"Student {i:04d}",
        "email": f"s{i:04d}@mit.edu",
        "arm_coalition": i % 7 == 0,   # ~14% eligible for the ARM subsidy
    }


def resolve_student(user_id: str) -> tuple[str, dict]:
    if user_id.startswith("s") and user_id[1:].isdigit():
        i = int(user_id[1:])
        student = fake_student(i)
    elif user_id.startswith("9") and user_id.isdigit() and len(user_id) == 9:
        i = int(user_id[1:])
        student = fake_student(i)
    else:
        raise HTTPException(404, "unknown student")

    if student["mit_id"] != user_id and student["kerberos"] != user_id:
        # MIT ID parsing above must resolve to the corresponding fake student.
        raise HTTPException(404, "unknown student")
    return student["kerberos"], student


def ticket_request(kerberos: str, student: dict) -> dict:
    if kerberos not in ticket_requests:
        ticket_requests[kerberos] = {
            "user_id": kerberos,
            "mit_id": student["mit_id"],
            "requested": 4,
            "assigned": 4,
            "version": 0,
        }
    return dict(ticket_requests[kerberos])


@app.get("/atlas/request-ticket")
def get_ticket_request(
    user_id: str | None = None,
    x_dev_user: str | None = Header(default=None, alias="X-Dev-User"),
) -> dict:
    resolved_user_id = user_id or x_dev_user
    if not resolved_user_id:
        raise HTTPException(422, "user_id is required")
    kerberos, student = resolve_student(resolved_user_id)
    return ticket_request(kerberos, student)


@app.post("/atlas/request-ticket")
def post_ticket_request(payload: TicketRequestPayload) -> dict:
    kerberos, student = resolve_student(payload.user_id)
    current = ticket_request(kerberos, student)
    current["requested"] = payload.requested
    current["assigned"] = min(current["assigned"], payload.requested)
    current["version"] += 1
    ticket_requests[kerberos] = current
    return dict(current)


@app.get("/atlas/{kerberos}")
def get_student(kerberos: str) -> dict:
    if not (kerberos.startswith("s") and kerberos[1:].isdigit()):
        raise HTTPException(404, "unknown student")
    return fake_student(int(kerberos[1:]))
