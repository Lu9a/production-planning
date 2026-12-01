import math
import random
from time import perf_counter
from aps import plan


def optimize(manager, rule, iterations, seconds, seed, initial_temperature=30.0, cooling=0.995):
    rng = random.Random(seed)
    current = manager.sort_orders(manager.orders, rule)
    deadline = perf_counter() + seconds

    def score(order):
        manager.schedule = plan(order, manager.resources, manager.ops)
        return manager.evaluate_schedule()[0], manager.schedule

    cost, best = score(current)
    best_cost = cost
    temperature = initial_temperature
    for _ in range(iterations):
        if len(current) < 2 or perf_counter() >= deadline:
            break
        candidate = current.copy()
        i, j = rng.sample(range(len(current)), 2)
        candidate[i], candidate[j] = candidate[j], candidate[i]
        value, schedule = score(candidate)
        if value < best_cost:
            best_cost, best = value, schedule
        if value <= cost or rng.random() < math.exp((cost - value) / temperature):
            current, cost = candidate, value
        temperature = max(0.000001, temperature * cooling)
    manager.schedule = best
    return best
