"""Stand-in for Atlas's student API (the report's MockAPI, §4.4.2).

Fake students are kerberos s0000, s0001, ... with MIT IDs 900000000, 900000001, ...
"""
from fastapi import FastAPI, HTTPException

app = FastAPI(title="Mock Atlas")


def fake_student(i: int) -> dict:
    return {
        "mit_id": f"9{i:08d}",
        "kerberos": f"s{i:04d}",
        "display_name": f"Student {i:04d}",
        "email": f"s{i:04d}@mit.edu",
        "arm_coalition": i % 7 == 0,   # ~14% eligible for the ARM subsidy
    }


@app.get("/atlas/{kerberos}")
def get_student(kerberos: str) -> dict:
    if not (kerberos.startswith("s") and kerberos[1:].isdigit()):
        raise HTTPException(404, "unknown student")
    return fake_student(int(kerberos[1:]))
