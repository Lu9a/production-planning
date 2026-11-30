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
    "orders": ("product_id", "start_after", "deadline", "penalty"),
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
