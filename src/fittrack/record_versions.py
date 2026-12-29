"""Optional optimistic versions preserve old API clients and existing ZIP rows."""

import hashlib
from fittrack.store import encode
from fastapi import HTTPException


def version(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def check(request, current):
    expected = request.headers.get("x-fittrack-record-version")
    if expected and expected != version(current):
        raise HTTPException(
            409, "其他设备已修改此记录。当前表单已保留，请刷新原记录后重新编辑，避免覆盖。"
        )


def versions(hub, uid):
    store = hub.for_user(uid) if hasattr(hub, "for_user") else hub
    values = {}
    with store.lock:
        for table, route in [
            ("profiles", "profile"),
            ("bodies", "body"),
            ("workout_templates", "workout-templates"),
            ("entries", "entries"),
        ]:
            for row in store.rows(f"SELECT * FROM {table} WHERE user_id=?", (uid,)):
                endpoint = (
                    {"meal": "meals", "workout": "workouts", "plan": "plans"}[row["kind"]]
                    if table == "entries"
                    else route
                )
                key = row.get("id", row.get("date"))
                values[f"/{endpoint}/{key}"] = version(row["data"])
    return values
