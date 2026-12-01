from collections import defaultdict
from datetime import datetime, time, timedelta
from fastapi import APIRouter
import database

router = APIRouter()


@router.get("/api/timeline")
def timeline():
    resources = database.get_resources()
    rows = database.timeline_rows()
    busy = defaultdict(float)
    penalties = {}
    for row in rows:
        minutes = (row["end_at"] - row["start_at"]).total_seconds() / 60
        for key in ("worker_id", "machine_id"):
            if row[key] is not None:
                busy[row[key]] += minutes
        delay = max(0, (row["end_at"] - row["deadline"]).total_seconds() / 3600)
        penalties[row["order_id"]] = max(penalties.get(row["order_id"], 0), delay * row["weight"])
    finish = max((r["end_at"] for r in rows), default=None)
    capacity = 0
    if rows:
        start = min(r["start_at"] for r in rows)
        day = start.date()
        while day <= finish.date():
            begin = max(start, datetime.combine(day, time(8)))
            end = min(finish, datetime.combine(day, time(16)))
            capacity += max(0, (end - begin).total_seconds() / 60)
            day += timedelta(days=1)
    for r in resources:
        r["load"] = round(100 * busy[r["id"]] / capacity, 1) if capacity else 0
    return dict(resources=resources, operations=rows, finish=finish,
                penalty=round(sum(penalties.values()), 2), late=sum(v>0 for v in penalties.values()))
