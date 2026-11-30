import csv
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import database
from aps import DataManager
from generate_datasets import DATA, SIZES


def run():
    results = []
    for dataset, count in SIZES.items():
        schema = "experiment_" + uuid4().hex
        database.create_experiment_schema(schema)
        try:
            with patch.dict(os.environ, PGOPTIONS="-c search_path=" + schema):
                database.init_from_csv(DATA / "experiments" / dataset)
                manager = DataManager()
                for rule in ("FIFO", "EDD", "SPT", "LPT", "WSPT"):
                    start = perf_counter()
                    manager.build_schedule(rule)
                    elapsed = (perf_counter() - start) * 1000
                    penalty, late, longest, finish = manager.evaluate_schedule()
                    rows = database.get_last_schedule()
                    ends = {}
                    for row in rows:
                        key = row["order_id"]
                        ends[key] = max(ends.get(key, row["end_at"]), row["end_at"])
                    assert len(ends) == count and len(rows) == count * 3
                    delays = [max(0, (ends[o.id] - o.deadline).total_seconds() / 3600)
                              for o in manager.orders]
                    assert abs(penalty - sum(h * o.weight for h, o in zip(delays, manager.orders))) < 1e-8
                    assert (late, longest, finish) == (sum(h > 0 for h in delays), max(delays), max(ends.values()))
                    results.append((rule, dataset, round(penalty, 2), late, round(longest, 2),
                                    finish.strftime("%Y-%m-%d %H:%M"), round(elapsed, 1)))
        finally:
            database.remove_experiment_schema(schema)
    with Path(__file__).with_name("experiment_results.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(("Правило","Набор","Штраф","Просрочено","Макс. просрочка, ч","Окончание","Время, мс"))
        writer.writerows(results)
    for result in results:
        print(*result)


if __name__ == "__main__":
    run()
