"""Compare annealing parameters on the same medium dataset."""
import csv
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4
from unittest.mock import patch
import database as db
from aps import DataManager
from optimizer import optimize
from generate_datasets import DATA


def run():
    schema = "experiment_" + uuid4().hex
    db.create_experiment_schema(schema)
    results = []
    try:
        with patch.dict(os.environ, PGOPTIONS="-c search_path=" + schema):
            db.init_from_csv(DATA / "experiments" / "medium")
            manager = DataManager()
            for temperature in (5, 30, 100):
                for cooling in (0.97, 0.995):
                    start = perf_counter()
                    optimize(manager, "WSPT", 300, 3, 42, temperature, cooling)
                    elapsed = perf_counter() - start
                    penalty, late, _, _ = manager.evaluate_schedule()
                    assert len(manager.schedule) == 45
                    results.append((temperature, cooling, round(penalty, 2), late, round(elapsed, 3)))
    finally:
        db.remove_experiment_schema(schema)
    path = Path(__file__).with_name("lab4_parameters.csv")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("temperature", "cooling", "penalty", "late_orders", "seconds"))
        writer.writerows(results)
    return results


if __name__ == "__main__":
    print(run())
