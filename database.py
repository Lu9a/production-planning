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
    "orders": ("product_id", "start_after", "deadline", "penalty", "weight", "quantity"),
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
    if field in {"id", "seq", "dur", "product_id", "weight", "quantity"}:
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
        cur.execute("""
            CREATE TABLE IF NOT EXISTS schedule_item (
                id SERIAL PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(id),
                operation_id INTEGER NOT NULL REFERENCES operations(id),
                worker_id INTEGER NOT NULL REFERENCES resources(id),
                machine_id INTEGER REFERENCES resources(id),
                start_at TIMESTAMP NOT NULL,
                end_at TIMESTAMP NOT NULL CHECK (end_at > start_at)
            )
        """)
        cur.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS weight INTEGER NOT NULL DEFAULT 1 CHECK (weight BETWEEN 1 AND 5)")
        cur.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0)")
        for table in ("resources", "products", "operations", "orders"):
            name = sql.Identifier(table)
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(name))
            count = cur.fetchone()[0]
            if count:
                print(f"{table}: уже есть {count}, загрузка пропущена")
                counts[table] = count
                continue
            fields = ("id", *(f for f in FIELDS[table] if f != "quantity"))
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                name, sql.SQL(", ").join(map(sql.Identifier, fields)),
                sql.SQL(", ").join(sql.Placeholder() for _ in fields))
            with (directory / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                if table == "orders" and "quantity" in (reader.fieldnames or ()):
                    fields += ("quantity",)
                    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(name, sql.SQL(", ").join(map(sql.Identifier, fields)), sql.SQL(", ").join(sql.Placeholder() for _ in fields))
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

def save_schedule(items):
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        cur.execute("LOCK TABLE schedule_item IN SHARE ROW EXCLUSIVE MODE")
        cur.execute("DELETE FROM schedule_item")
        cur.executemany("""
            INSERT INTO schedule_item
                (order_id, operation_id, worker_id, machine_id, start_at, end_at)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, [(i.order_id, i.operation_id, i.worker_id, i.machine_id, i.start, i.end)
              for i in items])


def get_last_schedule():
    return _execute("""
        SELECT s.order_id, op.name AS operation, w.name AS worker, m.name AS machine,
               s.start_at, s.end_at,
               MAX(s.end_at) OVER (PARTITION BY s.order_id) > o.deadline AS overdue
        FROM schedule_item s
        JOIN orders o ON o.id = s.order_id
        JOIN operations op ON op.id = s.operation_id
        JOIN resources w ON w.id = s.worker_id
        LEFT JOIN resources m ON m.id = s.machine_id
        ORDER BY s.order_id, op.seq, s.id
    """)

def create_experiment_schema(name):
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))


def remove_experiment_schema(name):
    import re
    if not re.fullmatch(r"experiment_[0-9a-f]{32}", name):
        raise ValueError("Invalid experiment schema name")
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))
def insert_source(table, values):
    fields = (*FIELDS[table], "id")
    if not values or set(values) - set(fields):
        raise ValueError("Неизвестные поля")
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        ident = sql.Identifier(table)
        cur.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(ident))
        cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
            ident, sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(sql.Placeholder() for _ in values)), tuple(values.values()))
        key = cur.fetchone()[0]
        if "id" in values:
            cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence(%s,'id'),MAX(id)) FROM {}").format(ident), (table,))
        return key

def timeline_rows():
    return _execute("""
        SELECT s.id, s.order_id, op.name AS operation, s.worker_id, s.machine_id,
               w.name AS worker, m.name AS machine, s.start_at, s.end_at,
               o.deadline, o.weight,
               max(s.end_at) OVER (PARTITION BY s.order_id) > o.deadline AS overdue
        FROM schedule_item s JOIN operations op ON op.id=s.operation_id
        JOIN orders o ON o.id=s.order_id JOIN resources w ON w.id=s.worker_id
        LEFT JOIN resources m ON m.id=s.machine_id ORDER BY s.start_at,s.id
    """)
