"""Access to the production planning reference data and orders."""
import os
from contextlib import closing
from pathlib import Path

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor


FIELDS = {
    "resources": ("name", "category", "r_type"),
    "products": ("name",),
    "operations": ("product_id", "name", "seq", "dur", "worker_type", "machine_type"),
    "orders": ("product_id", "start_after", "deadline", "penalty", "weight"),
}


def connect():
    password_file = Path(__file__).with_name("db_password.txt")
    password = os.getenv("PGPASSWORD")
    if password is None and password_file.is_file():
        password = password_file.read_text(encoding="utf-8-sig").strip()
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        dbname=os.getenv("PGDATABASE", "production_planning"),
        user=os.getenv("PGUSER", "planner_user"),
        password=password, connect_timeout=5,
    )


def _execute(query, params=()):
    with closing(connect()) as conn, conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]


def get_resources():
    return _execute("SELECT * FROM resources ORDER BY id")


def get_products():
    return _execute("SELECT * FROM products ORDER BY id")


def get_operations(product_id):
    return _execute("SELECT * FROM operations WHERE product_id = %s ORDER BY seq", (product_id,))


def get_orders():
    return _execute("SELECT * FROM orders ORDER BY id")


def _columns(table, values):
    allowed = FIELDS[table]
    if not values or set(values).difference(allowed):
        raise ValueError(f"Expected fields from {allowed}")
    return [sql.Identifier(field) for field in values]


def add_record(table, **values):
    columns = _columns(table, values)
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
        sql.Identifier(table), sql.SQL(", ").join(columns),
        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
    )
    return _execute(query, tuple(values.values()))[0]["id"]


def update_record(table, record_id, **values):
    columns = _columns(table, values)
    assignments = sql.SQL(", ").join(sql.SQL("{} = %s").format(col) for col in columns)
    query = sql.SQL("UPDATE {} SET {} WHERE id = %s RETURNING id").format(
        sql.Identifier(table), assignments,
    )
    return bool(_execute(query, (*values.values(), record_id)))


def delete_record(table, record_id):
    if table not in FIELDS:
        raise ValueError("Unknown table")
    query = sql.SQL("DELETE FROM {} WHERE id = %s RETURNING id").format(sql.Identifier(table))
    return bool(_execute(query, (record_id,)))


def add_order(product_id, start_after, deadline, penalty=100):
    return add_record("orders", product_id=product_id, start_after=start_after,
                      deadline=deadline, penalty=penalty)


def delete_order(record_id):
    return delete_record("orders", record_id)
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation


def _csv_value(field, value):
    if value is None or not value.strip():
        if field == "machine_type":
            return None
        raise ValueError(f"{field}: пустое значение")
    if field in {"id", "seq", "dur", "product_id", "weight"}:
        return int(value)
    if field in {"start_after", "deadline"}:
        return datetime.strptime(value, "%Y-%m-%d %H:%M")
    if field == "penalty":
        return Decimal(value)
    return value.strip()


def init_from_csv(directory=None):
    directory = Path(directory) if directory else Path(__file__).with_name("data")
    counts = {}
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(48373118)")
        # Reuse the original table definitions in the active schema.
        schema = Path(__file__).with_name("create_tables.sql").read_text(encoding="utf-8-sig")
        for statement in schema.split(";"):
            if statement.strip().startswith("CREATE TABLE "):
                cur.execute(statement.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1))
        cur.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS weight INTEGER NOT NULL DEFAULT 1 CHECK (weight BETWEEN 1 AND 5)")
        for table in ("resources", "products", "operations", "orders"):
            name = sql.Identifier(table)
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(name))
            count = cur.fetchone()[0]
            if count:
                print(f"{table}: уже есть {count}, загрузка пропущена")
                counts[table] = count
                continue
            fields = ("id", *FIELDS[table])
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                name, sql.SQL(", ").join(map(sql.Identifier, fields)),
                sql.SQL(", ").join(sql.Placeholder() for _ in fields))
            with (directory / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                missing = set(fields).difference(reader.fieldnames or ())
                if missing:
                    print(f"{table}.csv: отсутствуют колонки {sorted(missing)}, файл пропущен")
                else:
                    for row in reader:
                        cur.execute("SAVEPOINT csv_row")
                        try:
                            cur.execute(query, tuple(_csv_value(f, row[f]) for f in fields))
                            count += 1
                        except (ValueError, InvalidOperation, psycopg2.DataError, psycopg2.IntegrityError) as err:
                            cur.execute("ROLLBACK TO SAVEPOINT csv_row")
                            print(f"{table}.csv, строка {reader.line_num}: {str(err).splitlines()[0]}")
                        cur.execute("RELEASE SAVEPOINT csv_row")
            if count:
                cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence(%s, 'id'), MAX(id)) FROM {}").format(name), (table,))
            counts[table] = count
            print(f"{table}: загружено из CSV {count}")
    return counts
