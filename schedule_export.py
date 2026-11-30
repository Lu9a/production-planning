import csv
from pathlib import Path

from database import get_last_schedule


HEADERS = ("Заказ", "Операция", "Сотрудник", "Станок", "Начало", "Окончание", "Просрочка")


def export_schedule():
    rows = [
        (str(r["order_id"]), r["operation"], r["worker"], r["machine"] or "",
         r["start_at"].strftime("%Y-%m-%d %H:%M"), r["end_at"].strftime("%Y-%m-%d %H:%M"),
         "Да" if r["overdue"] else "Нет")
        for r in get_last_schedule()
    ]
    path = Path(__file__).with_name("schedule.csv")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(HEADERS)
        writer.writerows(rows)

    table = [HEADERS, *rows]
    widths = [max(map(len, column)) for column in zip(*table)]
    for row in table:
        print(" | ".join(value.ljust(width) for value, width in zip(row, widths)))
    print(f"Сохранено строк: {len(rows)}. Файл: {path.name}")


if __name__ == "__main__":
    export_schedule()
