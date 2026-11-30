"""Generate reproducible CSV inputs for the priority-rule experiment."""
import csv
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path

DATA = Path(__file__).with_name("data")
SIZES = {"small": 5, "medium": 15, "large": 30}
SEED = 42


def generate(root):
    random.seed(SEED)
    for name, count in SIZES.items():
        folder = root / name
        folder.mkdir(parents=True, exist_ok=True)
        for filename in ("resources.csv", "products.csv"):
            shutil.copyfile(DATA / filename, folder / filename)
        with (DATA / "operations.csv").open(encoding="utf-8", newline="") as src:
            operations = list(csv.DictReader(src))
        for op in operations:
            op["dur"] = int(op["dur"]) + random.choice((-5, 0, 5, 10))
        with (folder / "operations.csv").open("w", encoding="utf-8", newline="") as dst:
            writer = csv.DictWriter(dst, fieldnames=list(operations[0]))
            writer.writeheader()
            writer.writerows(operations)
        products = sorted({int(op["product_id"]) for op in operations})
        start = datetime(2026, 11, 23, 8)
        with (folder / "orders.csv").open("w", encoding="utf-8", newline="") as dst:
            writer = csv.writer(dst)
            writer.writerow(("id", "product_id", "start_after", "deadline", "penalty", "weight"))
            for order_id in range(1, count + 1):
                deadline = start + timedelta(minutes=random.randrange(60, 481, 15))
                writer.writerow((order_id, random.choice(products), start.strftime("%Y-%m-%d %H:%M"),
                                 deadline.strftime("%Y-%m-%d %H:%M"), 100, random.randint(1, 5)))


if __name__ == "__main__":
    generate(DATA / "experiments")
