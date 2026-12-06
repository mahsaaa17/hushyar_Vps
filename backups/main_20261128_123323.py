import os
from fastapi import FastAPI, HTTPException
from psycopg import connect
from psycopg.rows import dict_row

app = FastAPI(
    title="HOOSHYAR API",
    version="1.0.0",
    description="Grounded Theory Research Platform"
)

def get_db():
    return connect(
        host=os.getenv("DB_HOST", "postgres"),
        dbname=os.getenv("DB_NAME", "hooshyar_app"),
        user=os.getenv("DB_USER", "hooshyar_app"),
        password=os.environ["DB_PASSWORD"],
        row_factory=dict_row
    )

@app.get("/health")
def health():
    try:
        with get_db() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        raise HTTPException(status_code=503, detail="Database unavailable")

@app.get("/stages")
def get_stages():
    with get_db() as conn:
        return conn.execute(
            "SELECT stage_number, stage_name, description FROM research_stages ORDER BY stage_number"
        ).fetchall()

@app.get("/interviews")
def get_interviews():
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM interviews ORDER BY interview_code"
        ).fetchall()

@app.get("/stages/{stage_number}/versions")
def get_versions(stage_number: int):
    if stage_number not in range(1, 6):
        raise HTTPException(400, "Invalid stage number")

    with get_db() as conn:
        return conn.execute(
            """SELECT * FROM stage_versions
               WHERE stage_number = %s
               ORDER BY version_number DESC""",
            (stage_number,)
        ).fetchall()

@app.post("/stages/{stage_number}/versions")
def create_version(stage_number: int, payload: dict):
    if stage_number not in range(1, 6):
        raise HTTPException(400, "Invalid stage number")

    inputs = payload.get("input_version_ids", [])
    with get_db() as conn:
        if stage_number > 1:
            previous = conn.execute(
                """SELECT id FROM stage_versions
                   WHERE stage_number = %s AND status = 'approved'
                   ORDER BY version_number DESC LIMIT 1""",
                (stage_number - 1,)
            ).fetchone()

            if not previous:
                raise HTTPException(
                    409,
                    f"Stage {stage_number - 1} needs an approved version first"
                )

            if str(previous["id"]) not in [str(x) for x in inputs]:
                raise HTTPException(
                    409,
                    "The latest approved previous-stage version must be included"
                )

        for input_id in inputs:
            found = conn.execute(
                "SELECT id FROM stage_versions WHERE id = %s AND status = 'approved'",
                (input_id,)
            ).fetchone()
            if not found:
                raise HTTPException(409, f"Input version {input_id} is not approved")

        version = conn.execute(
            """SELECT COALESCE(MAX(version_number), 0) + 1 AS next_version
               FROM stage_versions WHERE stage_number = %s""",
            (stage_number,)
        ).fetchone()["next_version"]

        row = conn.execute(
            """INSERT INTO stage_versions
               (stage_number, version_number, output_data, status, created_by)
               VALUES (%s, %s, %s, 'draft', %s)
               RETURNING *""",
            (stage_number, version, payload.get("output_data", {}),
             payload.get("created_by", "researcher"))
        ).fetchone()

        for input_id in inputs:
            conn.execute(
                """INSERT INTO stage_version_inputs
                   (stage_version_id, input_version_id) VALUES (%s, %s)""",
                (row["id"], input_id)
            )

        return row

@app.post("/versions/{version_id}/approve")
def approve_version(version_id: str, payload: dict):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM stage_versions WHERE id = %s FOR UPDATE",
            (version_id,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "Version not found")

        if row["status"] != "draft" and row["status"] != "under_review":
            raise HTTPException(409, "Only draft or under-review versions can be approved")

        if row["stage_number"] > 1:
            previous = conn.execute(
                """SELECT id FROM stage_versions
                   WHERE stage_number = %s AND status = 'approved'
                   ORDER BY version_number DESC LIMIT 1""",
                (row["stage_number"] - 1,)
            ).fetchone()

            linked = conn.execute(
                """SELECT 1 FROM stage_version_inputs
                   WHERE stage_version_id = %s AND input_version_id = %s""",
                (version_id, previous["id"] if previous else None)
            ).fetchone()

            if not linked:
                raise HTTPException(409, "Required approved input version is missing")

        conn.execute(
            """UPDATE stage_versions
               SET status = 'approved', approved_by = %s, approved_at = NOW()
               WHERE id = %s""",
            (payload.get("researcher", "researcher"), version_id)
        )

        conn.execute(
            """INSERT INTO stage_approvals
               (stage_version_id, decision, researcher, comment)
               VALUES (%s, 'approved', %s, %s)""",
            (version_id, payload.get("researcher", "researcher"),
             payload.get("comment"))
        )

        conn.execute(
            """INSERT INTO research_audit_log
               (entity_type, entity_id, action, actor)
               VALUES ('stage_version', %s, 'approved', %s)""",
            (version_id, payload.get("researcher", "researcher"))
        )

        return {"status": "approved", "version_id": version_id}
