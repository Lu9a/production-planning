import csv
import os
from pathlib import Path
from statistics import mean
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import database as db
from aps import DataManager, plan
from optimizer import optimize
from generate_datasets import DATA, SIZES


def trial(manager, rule, seed=None):
    start = perf_counter()
    if seed is None:
        orders = manager.sort_orders(manager.orders, rule)
        manager.schedule = plan(orders, manager.resources, manager.ops)
    else:
        optimize(manager, rule, 300, 3, seed, 30, 0.97)
    penalty, late, _, _ = manager.evaluate_schedule()
    assert len(manager.schedule) == len(manager.orders) * 3
    return penalty, late, perf_counter() - start


def run():
    report, raw = [], []
    for dataset in SIZES:
        schema = "experiment_" + uuid4().hex
        db.create_experiment_schema(schema)
        try:
            with patch.dict(os.environ, PGOPTIONS="-c search_path=" + schema):
                db.init_from_csv(DATA / "experiments" / dataset)
                manager = DataManager()
                rules = {r:trial(manager,r) for r in ("FIFO","EDD","SPT","LPT","WSPT")}
                best = min(rules,key=lambda r:rules[r][0])
                samples = [trial(manager,best,seed) for seed in range(41,46)]
                for seed, row in enumerate(samples,41):
                    raw.append((dataset,best,seed,*row))
                for label, rows in [("ASAP / EDD",[rules["EDD"]]),(best,[rules[best]]),("Отжиг / "+best,samples)]:
                    scores, late, times = zip(*rows)
                    report.append((dataset,label,min(scores),mean(scores),max(scores),mean(late),mean(times)))
        finally:
            db.remove_experiment_schema(schema)
    for name,header,rows in [
        ("lab5_comparison","Набор,Подход,Лучший штраф,Средний штраф,Худший штраф,Просрочено в среднем,Время с",report),
        ("lab5_runs","Набор,Правило,seed,Штраф,Просрочено,Время с",raw)]:
        with Path(__file__).with_name(name+".csv").open("w",encoding="utf-8-sig",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(header.split(","))
            writer.writerows(rows)


if __name__ == "__main__":
    run()
