import database
from psycopg2 import IntegrityError
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import List, Optional

# ═══════════════════════════════════════════════════
#  МОДЕЛИ ДАННЫХ
# ═══════════════════════════════════════════════════
@dataclass
class Resource:
    id: int; name: str; category: str; r_type: str

@dataclass
class Operation:
    id: int; product_id: int; name: str; seq: int; dur: int
    worker_type: str; machine_type: Optional[str] = None

@dataclass
class Product:
    id: int; name: str

@dataclass
class Order:
    id: int; product_id: int; start_after: datetime; deadline: datetime; penalty: float = 100.0; weight: int = 1; quantity: int = 1

@dataclass
class ScheduleItem:
    order_id: int; op_name: str; worker_name: str; machine_name: str; start: datetime; end: datetime
    operation_id: int; worker_id: int; machine_id: Optional[int]

# ═══════════════════════════════════════════════════
#  МЕНЕДЖЕР ДАННЫХ И ЛОГИКА
# ═══════════════════════════════════════════════════
def plan(order_list, resource_list, operations):
    schedule = []
    res_busy = {r.id: datetime.min for r in resource_list}
    # Алгоритм ASAP со сквозным поиском интервалов[cite: 2, 3]
    for order in order_list:
        ops = sorted([o for o in operations if o.product_id == order.product_id], key=lambda x: x.seq)
        last_end = order.start_after
        for op in ops * order.quantity:
            workers = [r for r in resource_list if r.category == "Сотрудник" and r.r_type == op.worker_type]
            machines = [r for r in resource_list if r.category == "Станок" and r.r_type == op.machine_type] if op.machine_type else [None]
            if not workers or not machines: raise ValueError("Missing resource") 
            curr, found, limit = last_end, False, 0
            while not found and limit < 1000:
                limit += 1
                if curr.hour < 8: curr = curr.replace(hour=8, minute=0)
                if curr.hour >= 16: curr = (curr + timedelta(days=1)).replace(hour=8, minute=0)
                if curr + timedelta(minutes=op.dur) > curr.replace(hour=16, minute=0):
                    curr = (curr + timedelta(days=1)).replace(hour=8, minute=0); continue
                for w in workers:
                    for m in machines:
                        m_f = res_busy[m.id] if m else datetime.min
                        if res_busy[w.id] <= curr and m_f <= curr:
                            start, end = curr, curr + timedelta(minutes=op.dur)
                            schedule.append(ScheduleItem(order.id, op.name, w.name, m.name if m else "-", start, end, op.id, w.id, m.id if m else None))
                            res_busy[w.id], last_end, found = end, end, True
                            if m: res_busy[m.id] = end
                            break
                    if found: break
                if not found: curr += timedelta(minutes=15)
            if not found: raise ValueError("Operation could not be scheduled")
    return schedule


class DataManager:
    def __init__(self):
        self.schedule = []
        self.reload()

    def reload(self):
        self.resources = [Resource(**row) for row in database.get_resources()]
        self.products = [Product(**row) for row in database.get_products()]
        self.ops = [Operation(**row) for product in self.products
                    for row in database.get_operations(product.id)]
        self.orders = [Order(**row) for row in database.get_orders()]

    def add_res(self, n, c, t):
        if not n or not c or not t:
            return False
        database.add_record("resources", name=n, category=c, r_type=t)
        self.reload()
        return True

    def add_prod(self, n):
        if not n:
            return None
        pid = database.add_record("products", name=n)
        self.reload()
        return Product(pid, n)

    def add_op(self, pid, n, dur, wt, mt):
        try:
            pid = int(pid)
            seq = max((op["seq"] for op in database.get_operations(pid)), default=0) + 1
            database.add_record("operations", product_id=pid, name=n, seq=seq,
                                dur=int(dur), worker_type=wt, machine_type=mt or None)
        except (ValueError, IntegrityError):
            return False
        self.reload()
        return True

    def add_order(self, pid, s_str, d_str):
        try:
            database.add_order(int(pid), datetime.strptime(s_str, "%d.%m.%Y %H:%M"),
                               datetime.strptime(d_str, "%d.%m.%Y %H:%M"))
        except (ValueError, IntegrityError):
            return False
        self.reload()
        return True

    def sort_orders(self, orders, rule):
        durations = {}
        for op in self.ops:
            durations[op.product_id] = durations.get(op.product_id, 0) + op.dur

        def priority(order):
            duration = durations.get(order.product_id, 0) * order.quantity
            if rule == "FIFO":
                return order.id
            if rule == "EDD":
                return order.deadline
            if rule == "SPT":
                return duration
            if rule == "LPT":
                return -duration
            if rule == "WSPT":
                return -order.weight / duration if duration else float("inf")
            raise ValueError(f"Неизвестное правило: {rule}")

        return sorted(orders, key=lambda order: (priority(order), order.id))

    def build_schedule(self, rule="EDD"):
        self.reload()
        self.schedule = plan(self.sort_orders(self.orders, rule), self.resources, self.ops)
        database.save_schedule(self.schedule)

    def evaluate_schedule(self):
        finish = {}
        for item in self.schedule:
            finish[item.order_id] = max(item.end, finish.get(item.order_id, item.end))
        weighted = longest = 0.0
        late = 0
        for order in self.orders:
            if order.id in finish and finish[order.id] > order.deadline:
                hours = (finish[order.id] - order.deadline).total_seconds() / 3600
                weighted += hours * order.weight
                longest = max(longest, hours)
                late += 1
        return weighted, late, longest, max(finish.values(), default=None)

# ═══════════════════════════════════════════════════
#  ИНТЕРФЕЙС (Задания №4-5)
# ═══════════════════════════════════════════════════
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("APS PRO | Производственное планирование")
        self.geometry("1100x800")
        self.dm = DataManager()
        self._build_ui()
        for page in (self.p1, self.p2, self.p3):
            page.refresh()

    def _build_ui(self):
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        self.p1 = ResPage(nb, self.dm); nb.add(self.p1, text="1. Ресурсы")
        self.p2 = TechPage(nb, self.dm); nb.add(self.p2, text="2. Техпроцессы")
        self.p3 = OrderPage(nb, self.dm); nb.add(self.p3, text="3. Заказы")
        self.p4 = SchedPage(nb, self.dm); nb.add(self.p4, text="4. График")

class ResPage(tk.Frame):
    def __init__(self, p, dm):
        super().__init__(p)
        self.dm = dm
        f = tk.Frame(self); f.pack(pady=10)
        self.en, self.ec, self.et = tk.Entry(f), ttk.Combobox(f, values=["Сотрудник", "Станок"], state="readonly"), tk.Entry(f)
        for i, l in enumerate(["Имя:", "Категория:", "Спец/Тип:"]): tk.Label(f, text=l).grid(row=0, column=i*2)
        self.en.grid(row=0, column=1); self.ec.grid(row=0, column=3); self.et.grid(row=0, column=5)
        tk.Button(f, text="Добавить", command=self.add).grid(row=0, column=6, padx=10)
        self.tree = ttk.Treeview(self, columns=(1,2,3,4), show="headings")
        for i, h in enumerate(["ID", "Имя", "Категория", "Специализация"], 1): self.tree.heading(i, text=h)
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)

    def add(self):
        if self.dm.add_res(self.en.get(), self.ec.get(), self.et.get()): self.refresh()
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for r in self.dm.resources: self.tree.insert("", "end", values=(r.id, r.name, r.category, r.r_type))

class TechPage(tk.Frame):
    def __init__(self, p, dm):
        super().__init__(p)
        self.dm = dm
        f1 = tk.LabelFrame(self, text="Шаг 1: Создать изделие"); f1.pack(fill="x", padx=10, pady=5)
        self.ep = tk.Entry(f1); self.ep.pack(side="left", padx=10, pady=10)
        tk.Button(f1, text="Создать", command=self.add_p).pack(side="left")
        f2 = tk.LabelFrame(self, text="Шаг 2: Добавить операцию в техпроцесс"); f2.pack(fill="x", padx=10, pady=5)
        self.epid, self.en, self.ed, self.ew, self.em = tk.Entry(f2, width=5), tk.Entry(f2), tk.Entry(f2, width=5), tk.Entry(f2), tk.Entry(f2)
        for i, (l, e) in enumerate([("PID", self.epid), ("Название", self.en), ("Мин", self.ed), ("Сотр", self.ew), ("Стан", self.em)]):
            tk.Label(f2, text=l).grid(row=0, column=i*2, padx=2); e.grid(row=0, column=i*2+1, padx=5, pady=10)
        tk.Button(f2, text="Добавить", command=self.add_o).grid(row=0, column=10, padx=10)
        self.tree = ttk.Treeview(self, columns=(1,2,3,4,5), show="headings")
        for i, h in enumerate(["PID", "№", "Операция", "Спец. сотр.", "Тип станка"], 1): self.tree.heading(i, text=h)
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)

    def add_p(self):
        if self.dm.add_prod(self.ep.get()): messagebox.showinfo("Успех", "Изделие зарегистрировано")
    def add_o(self):
        if self.dm.add_op(self.epid.get(), self.en.get(), self.ed.get(), self.ew.get(), self.em.get()): self.refresh()
        else: messagebox.showerror("Ошибка", "Проверьте PID (число) и длительность")
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for o in self.dm.ops: self.tree.insert("", "end", values=(o.product_id, o.seq, o.name, o.worker_type, o.machine_type if o.machine_type else "-"))

class OrderPage(tk.Frame):
    def __init__(self, p, dm):
        super().__init__(p)
        self.dm = dm
        f = tk.Frame(self); f.pack(pady=10)
        self.ei, self.es, self.ed = tk.Entry(f, width=5), tk.Entry(f), tk.Entry(f)
        self.es.insert(0, datetime.now().strftime("%d.%m.%Y 08:00"))
        self.ed.insert(0, (datetime.now() + timedelta(days=2)).strftime("%d.%m.%Y 16:00"))
        for i, (l, e) in enumerate([("PID изделия", self.ei), ("Старт после", self.es), ("Дедлайн", self.ed)]):
            tk.Label(f, text=l).grid(row=0, column=i*2); e.grid(row=0, column=i*2+1, padx=5)
        tk.Button(f, text="Разместить заказ", command=self.add).grid(row=0, column=6, padx=10)
        self.tree = ttk.Treeview(self, columns=(1,2,3,4), show="headings")
        for i, h in enumerate(["ID Заказа", "PID", "Начать после", "Крайний срок"], 1): self.tree.heading(i, text=h)
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)

    def add(self):
        if self.dm.add_order(self.ei.get(), self.es.get(), self.ed.get()): self.refresh()
        else: messagebox.showerror("Ошибка", "Неверный формат даты или PID")
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for o in self.dm.orders: self.tree.insert("", "end", values=(o.id, o.product_id, o.start_after.strftime("%d.%m %H:%M"), o.deadline.strftime("%d.%m %H:%M")))

class SchedPage(tk.Frame):
    def __init__(self, p, dm):
        super().__init__(p)
        self.dm = dm
        tk.Label(self, text="Правило приоритета").pack()
        self.rule = ttk.Combobox(self, values=("FIFO", "EDD", "SPT", "LPT", "WSPT"), state="readonly")
        self.rule.set("EDD")
        self.rule.pack()
        tk.Button(self, text="🚀 СФОРМИРОВАТЬ РАСПИСАНИЕ (ASAP)", bg="#22c55e", fg="white", font=("Arial", 10, "bold"), command=self.run).pack(pady=15)
        self.lbl = tk.Label(self, text="Показатели появятся после расчёта", font=("Arial", 12, "bold"), fg="#ef4444"); self.lbl.pack()
        self.tree = ttk.Treeview(self, columns=(1,2,3,4,5,6), show="headings")
        for i, h in enumerate(["Заказ", "Операция", "Исполнитель", "Оборудование", "Начало", "Конец"], 1): self.tree.heading(i, text=h)
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)

    def run(self):
        self.dm.build_schedule(self.rule.get())
        self.tree.delete(*self.tree.get_children())
        for i in self.dm.schedule:
            self.tree.insert("", "end", values=(f"#{i.order_id}", i.op_name, i.worker_name, i.machine_name, i.start.strftime("%d.%m %H:%M"), i.end.strftime("%d.%m %H:%M")))
        weighted, late, longest, end = self.dm.evaluate_schedule()
        ending = end.strftime("%d.%m.%Y %H:%M") if end else "—"
        self.lbl.config(text=f"Взвешенный штраф: {weighted:.2f} | Просрочено заказов: {late} | "
                             f"Макс. просрочка: {longest:.2f} ч | Окончание: {ending}")

if __name__ == "__main__":
    from database import init_from_csv
    init_from_csv()
    App().mainloop()