import csv
import io
from pathlib import Path
from time import perf_counter
from fastapi.staticfiles import StaticFiles
from datetime import datetime
from typing import Literal
from contextlib import asynccontextmanager

import psycopg2
from fastapi import FastAPI, Body, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
import database as db
from aps import DataManager, plan
from optimizer import optimize
from schedule_export import HEADERS


@asynccontextmanager
async def startup(app):
    db.init_from_csv()
    yield


app = FastAPI(title="Производственное планирование", lifespan=startup)
Entity = Literal["resources", "products", "operations", "orders"]


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


class Run(BaseModel):
    rule: Literal["FIFO","EDD","SPT","LPT","WSPT"] = "EDD"
    algorithm: Literal["priority","annealing"] = "priority"
    iterations: int = Field(300, ge=1, le=100000)
    seconds: float = Field(3, gt=0, le=60)
    initial_temperature: float = Field(30, gt=0, le=1000000)
    cooling: float = Field(0.995, gt=0, lt=1)
    seed: int = 42


@app.post("/api/schedule/run")
def run(settings: Run, summary: bool = False):
    start = perf_counter()
    m = DataManager()
    try:
        if settings.algorithm == "annealing":
            items = optimize(m, settings.rule, settings.iterations, settings.seconds, settings.seed, settings.initial_temperature, settings.cooling)
        else:
            items = plan(m.sort_orders(m.orders, settings.rule), m.resources, m.ops)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.save_schedule(items)
    rows = db.get_last_schedule()
    if summary:
        m.schedule = items
        penalty, late, _, _ = m.evaluate_schedule()
        return dict(rows=rows, penalty=penalty, late=late, seconds=perf_counter()-start)
    return rows


@app.get("/api/schedule")
def schedule(sort: str = "", descending: bool = False):
    rows = db.get_last_schedule()
    if not rows:
        raise HTTPException(404, "Сохранённое расписание отсутствует")
    if sort:
        if sort not in rows[0]:
            raise HTTPException(400,"Неизвестный столбец")
        rows.sort(key=lambda r: (r[sort] is None,r[sort]),reverse=descending)
    return rows


@app.get("/api/schedule/export")
def export():
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(HEADERS)
    for r in schedule():
        writer.writerow((r["order_id"],r["operation"],r["worker"],r["machine"],
                         r["start_at"],r["end_at"],"Да" if r["overdue"] else "Нет"))
    return Response(stream.getvalue().encode("utf-8-sig"),media_type="text/csv",
                    headers={"Content-Disposition":"attachment; filename=schedule.csv"})


@app.get("/api/products/{id}/operations")
def operations(id: int):
    if not any(p["id"] == id for p in db.get_products()):
        raise HTTPException(404, "Изделие отсутствует")
    return db.get_operations(id)


@app.get("/api/{entity}")
def read(entity: Entity):
    if entity == "operations":
        return [r for p in db.get_products() for r in db.get_operations(p["id"])]
    return {"orders":db.get_orders,"products":db.get_products,"resources":db.get_resources}[entity]()


def insert(entity, raw):
    optional = {"machine_type","weight","penalty","quantity"}
    missing = set(db.FIELDS[entity]) - optional - raw.keys()
    if missing:
        raise ValueError("Отсутствуют поля: " + ", ".join(sorted(missing)))
    values = {k:db._csv_value(k, "" if v is None else str(v)) for k,v in raw.items()}
    if entity == "orders" and values["deadline"] <= values["start_after"]:
        raise ValueError("Срок окончания должен быть позже начала")
    try:
        return db.insert_source(entity,values)
    except psycopg2.IntegrityError as exc:
        raise ValueError(exc.diag.message_detail or exc.diag.message_primary) from exc


@app.post("/api/{entity}", status_code=201)
def add(entity: Entity, data: dict = Body(...)):
    try:
        return {"id":insert(entity,data)}
    except (ValueError, ArithmeticError, psycopg2.DataError) as exc:
        raise HTTPException(400,str(exc))


@app.post("/api/{entity}/import")
def import_csv(entity: Entity, file: UploadFile):
    try:
        reader = csv.DictReader(io.StringIO(file.file.read().decode("utf-8-sig")),strict=True)
        errors = []
        loaded = 0
        for line,row in enumerate(reader,2):
            try:
                insert(entity,row)
                loaded += 1
            except (ValueError, ArithmeticError, psycopg2.DataError) as exc:
                errors.append({"line":line,"reason":str(exc)})
        return {"loaded":loaded,"rejected":len(errors),"errors":errors}
    except (UnicodeError,csv.Error) as exc:
        raise HTTPException(400,str(exc))


@app.delete("/api/{entity}/{id}")
def delete(entity: Entity, id: int):
    try:
        if not db.delete_record(entity,id):
            raise HTTPException(404,"Запись отсутствует")
    except psycopg2.IntegrityError:
        raise HTTPException(400,"На запись ссылаются другие строки")
    return {"deleted":id}

from timeline import router as timeline_router
app.router.routes.insert(0, timeline_router.routes[0])
app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True), name="web")
