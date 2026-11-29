# AI-assisted reusable example source:
# https://github.com/kitamura-tetsuo/atcoder-environment/tree/main/past_questions/ahc073
"""AHC073: reverse greedy, local search, annealing, beam search and delta evaluation."""

import argparse
import heapq
import math
import os
import random
import sys
import time
from typing import NamedTuple

METHOD = "greedy"
BACKEND = "ortools"
METHODS = ("greedy", "hill", "anneal", "beam", "delta")
BACKENDS = ("none", "scipy", "ortools")
STEPS = 180
WIDTH = 24
SECONDS = 1.55


def dist(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def midpoint(p, c):
    return ((p[0] + c[0]) // 2, (p[1] + c[1]) // 2)


def align(p, c):
    # Walk at most twice, toward c, to make both coordinates have matching parity.
    return (
        p[0] + ((1 if c[0] > p[0] else -1) if (p[0] ^ c[0]) & 1 else 0),
        p[1] + ((1 if c[1] > p[1] else -1) if (p[1] ^ c[1]) & 1 else 0),
    )


def transition(p, goal, circles, action):
    # Reverse a forward teleport: land at c and leave the midpoint as a circle.
    if action == 0:
        return dist(p, goal), circles
    i = action - 1
    c = circles[i]
    q = align(p, c)
    new = circles[:i] + (midpoint(q, c),) + circles[i + 1 :]
    return dist(p, q) + 1 + dist(c, goal), new


def estimate(p, goal, circles):
    # Cheap one-leg estimate, without actually moving the circles.
    best = dist(p, goal)
    for c in circles:
        d = 1 + ((p[0] ^ c[0]) & 1) + ((p[1] ^ c[1]) & 1) + dist(c, goal)
        best = min(best, d)
    return best


def choose(p, goal, following, circles, forced=-1):
    if forced >= 0:
        cost, new = transition(p, goal, circles, forced)
        return forced, cost, new
    best = None
    for action in range(len(circles) + 1):
        cost, new = transition(p, goal, circles, action)
        # Rank by immediate cost plus discounted next-leg cost.
        rank = 4 * cost + (3 * estimate(goal, following, new) if following else 0)
        if best is None or rank < best[0]:
            best = (rank, action, cost, new)
    return best[1:]


def facility_cost(points, selected):
    return sum(min(dist(p, c) for c in selected) for p in points)


def greedy_facilities(points, k):
    # Greedy k-median: add the candidate that most reduces coverage cost.
    selected = []
    for _ in range(k):
        c = min(
            (p for p in points if p not in selected),
            key=lambda p: (facility_cost(points, selected + [p]), p),
        )
        selected.append(c)
    return tuple(sorted(selected))


def scipy_facilities(points, k, fallback):
    # Binary facility variables y[j] and assignment variables x[i,j].
    # Minimize sum(d[i,j] * x[i,j]), subject to opening exactly k facilities.
    # Avoid excessive BLAS threads for this small optimization model.
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    n = len(points)
    size = n + n * n
    objective = np.zeros(size)
    rows, lower, upper = [], [], []

    def constraint(entries, lo, hi):
        row = np.zeros(size)
        for index, value in entries:
            row[index] = value
        rows.append(row)
        lower.append(lo)
        upper.append(hi)

    constraint([(j, 1) for j in range(n)], k, k)
    for i, p in enumerate(points):
        constraint([(n + i * n + j, 1) for j in range(n)], 1, 1)
        for j, c in enumerate(points):
            idx = n + i * n + j
            objective[idx] = dist(p, c)
            constraint([(idx, 1), (j, -1)], -np.inf, 0)

    result = milp(
        objective,
        integrality=np.ones(size, dtype=int),
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(np.array(rows), lower, upper),
        options={"time_limit": 0.15},
    )
    if result.x is None:
        return fallback
    selected = tuple(sorted(points[j] for j in range(n) if result.x[j] > 0.5))
    return selected if len(selected) == k else fallback


def ortools_facilities(points, k, fallback):
    # Use the same binary k-median formulation via the lightweight MIP wrapper.
    from ortools.linear_solver import pywraplp

    n = len(points)
    model = pywraplp.Solver.CreateSolver("SCIP")
    if model is None:
        raise RuntimeError("SCIP is unavailable in this OR-Tools installation")
    model.SetTimeLimit(150)
    model.SetNumThreads(1)
    y = [model.BoolVar(f"y_{j}") for j in range(n)]
    x = [[model.BoolVar(f"x_{i}_{j}") for j in range(n)] for i in range(n)]
    model.Add(sum(y) == k)
    for i in range(n):
        model.Add(sum(x[i]) == 1)
        for j in range(n):
            model.Add(x[i][j] <= y[j])
    model.Minimize(
        sum(dist(p, c) * x[i][j] for i, p in enumerate(points) for j, c in enumerate(points))
    )
    model.SetHint(y, [int(c in fallback) for c in points])
    status = model.Solve()
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return fallback
    return tuple(sorted(points[j] for j in range(n) if y[j].solution_value() > 0.5))


def initial_circles(path, k, backend):
    # The final forward circles are unrestricted. Optimize the initial reverse ones.
    points = list(dict.fromkeys(path[1:11]))
    if len(points) < k:
        return tuple([path[0]] * k)
    fallback = greedy_facilities(points, k)
    if backend == "none":
        return fallback
    solve = scipy_facilities if backend == "scipy" else ortools_facilities
    selected = solve(points, k, fallback)
    if len(selected) == k and facility_cost(points, selected) <= facility_cost(points, fallback):
        return selected
    return fallback


class Plan(NamedTuple):
    states: list
    actions: list
    costs: list
    total: int


def rollout(path, initial, policy, old=None, start=0):
    # Reuse the unchanged prefix when only policy[start] is mutated.
    if old is None:
        states, actions, costs = [initial], [], []
        total = 0
        start = 0
    else:
        states = old.states[: start + 1]
        actions = old.actions[:start]
        costs = old.costs[:start]
        total = old.total

    for i in range(start, len(policy)):
        following = path[i + 2] if i + 2 < len(path) else None
        action, cost, new = choose(path[i], path[i + 1], following, states[-1], policy[i])
        actions.append(action)
        costs.append(cost)
        states.append(new)
        if old is None:
            total += cost
        else:
            total += cost - old.costs[i]
            # Once the state rejoins the old trajectory, all later choices are identical.
            if new == old.states[i + 1]:
                states.extend(old.states[i + 2 :])
                actions.extend(old.actions[i + 1 :])
                costs.extend(old.costs[i + 1 :])
                break
    return Plan(states, actions, costs, total)


def local_search(path, initial, method, rng, steps, deadline):
    policy = [-1] * (len(path) - 1)
    current = rollout(path, initial, policy)
    best = current
    for step in range(steps):
        if time.perf_counter() >= deadline:
            break
        i = rng.randrange(len(policy))
        previous = policy[i]
        proposed = rng.randrange(-1, len(initial) + 1)
        if previous == proposed:
            continue
        policy[i] = proposed
        if method == "delta":
            candidate = rollout(path, initial, policy, old=current, start=i)
        else:
            candidate = rollout(path, initial, policy)
        delta = candidate.total - current.total
        accept = delta <= 0
        if method == "anneal" and not accept:
            # Geometric cooling; objective is the actual number of operations.
            temperature = 35.0 * (0.3 / 35.0) ** (step / max(1, steps - 1))
            accept = rng.random() < math.exp(-delta / temperature)
        if accept:
            current = candidate
            if current.total < best.total:
                best = current
        else:
            policy[i] = previous
    return best


class Node(NamedTuple):
    cost: int
    circles: tuple
    parent: object
    action: int


def beam_search(path, initial, width, deadline):
    baseline = rollout(path, initial, [-1] * (len(path) - 1))
    beam = [Node(0, initial, None, -1)]
    depth = 0
    for i in range(len(path) - 1):
        if time.perf_counter() >= deadline:
            break
        p, goal = path[i], path[i + 1]
        following = path[i + 2] if i + 2 < len(path) else None
        unique = {}
        for node in beam:
            for action in range(len(initial) + 1):
                extra, new = transition(p, goal, node.circles, action)
                cost = node.cost + extra
                key = tuple(sorted(new))
                if key not in unique or cost < unique[key].cost:
                    unique[key] = Node(cost, new, node, action)
        beam = heapq.nsmallest(
            width,
            unique.values(),
            key=lambda node: 4 * node.cost
            + (3 * estimate(goal, following, node.circles) if following else 0),
        )
        depth += 1

    # Reconstruct the best prefix and greedily finish if the time limit cut us off.
    node = beam[0]
    prefix = []
    while node.parent is not None:
        prefix.append(node.action)
        node = node.parent
    policy = list(reversed(prefix)) + [-1] * (len(path) - 1 - depth)
    plan = rollout(path, initial, policy)
    return plan if plan.total < baseline.total else baseline


def walk(p, goal):
    di, dj = goal[0] - p[0], goal[1] - p[1]
    return ["D" if di > 0 else "U"] * abs(di) + ["R" if dj > 0 else "L"] * abs(dj)


def emit_forward(path, plan, k, limit):
    reverse_ops = []
    for i, action in enumerate(plan.actions):
        p, goal = path[i], path[i + 1]
        if action == 0:
            reverse_ops.extend(walk(p, goal))
        else:
            c = plan.states[i][action - 1]
            q = align(p, c)
            a, b = midpoint(q, c)
            reverse_ops.extend(walk(p, q))
            reverse_ops.append(f"J {a} {b}")
            reverse_ops.extend(walk(c, goal))
    assert len(reverse_ops) == plan.total
    if len(reverse_ops) > limit:
        # Guaranteed valid fallback: the original all-walking route.
        forward_path = list(reversed(path))
        circles = [forward_path[0]] * k
        ops = [
            op for a, b in zip(forward_path, forward_path[1:], strict=False) for op in walk(a, b)
        ]
    else:
        circles = plan.states[-1]
        opposite = {"U": "D", "D": "U", "L": "R", "R": "L"}
        ops = [opposite.get(op, op) for op in reversed(reverse_ops)]
    return "\n".join([f"{a} {b}" for a, b in circles] + ops)


def solve(method, backend, steps, width, seed, seconds):
    started = time.perf_counter()
    n, m, k, limit = map(int, sys.stdin.readline().split())
    forward = [tuple(map(int, sys.stdin.readline().split())) for _ in range(m + 1)]
    path = forward[::-1]
    initial = initial_circles(path, k, backend)
    deadline = started + seconds
    if method == "greedy":
        plan = rollout(path, initial, [-1] * m)
    elif method == "beam":
        plan = beam_search(path, initial, width, deadline)
    else:
        plan = local_search(path, initial, method, random.Random(seed), steps, deadline)
    print(emit_forward(path, plan, k, limit))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=METHODS, default=METHOD)
    parser.add_argument("--backend", choices=BACKENDS, default=BACKEND)
    parser.add_argument("--steps", type=int, default=STEPS)
    parser.add_argument("--width", type=int, default=WIDTH)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--seconds", type=float, default=SECONDS)
    args = parser.parse_args()
    if args.steps < 0 or args.width < 1 or args.seconds <= 0:
        parser.error("steps >= 0, width >= 1 and seconds > 0 are required")
    solve(args.method, args.backend, args.steps, args.width, args.seed, args.seconds)


if __name__ == "__main__":
    main()
