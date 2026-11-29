# AI-assisted reusable example source:
# https://github.com/kitamura-tetsuo/atcoder-environment/tree/main/past_questions/ahc073
"""AHC073: delta / scipy — readable standalone example."""

import argparse
import os
import random
import sys
import time
from typing import NamedTuple

# ==========================================================================
# 1. Initial solution (compare library backends)
# ==========================================================================


def initial_solution(path, k):
    # The final forward circles are unrestricted. Optimize the initial reverse ones.
    points = list(dict.fromkeys(path[1:11]))
    if len(points) < k:
        return tuple([path[0]] * k)
    fallback = greedy_facilities(points, k)
    selected = select_facilities(points, k, fallback)
    if len(selected) == k and facility_cost(points, selected) <= facility_cost(points, fallback):
        return selected
    return fallback


def select_facilities(points, k, fallback):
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


# ==========================================================================
# 2. Search algorithm (compare heuristic methods)
# ==========================================================================


def optimize(path, initial, rng, steps, width, deadline):
    policy = [-1] * (len(path) - 1)
    current = rollout(path, initial, policy)

    for _ in range(steps):
        if time.perf_counter() >= deadline:
            break

        # Change one leg's action.
        i = rng.randrange(len(policy))
        proposed = rng.randrange(-1, len(initial) + 1)
        if proposed == policy[i]:
            continue
        candidate_policy = policy[:]
        candidate_policy[i] = proposed

        # Evaluate only the affected legs.
        candidate = rollout_delta(path, candidate_policy, current, i)
        delta = candidate.total - current.total

        # Accept only non-worsening moves.
        if delta <= 0:
            policy = candidate_policy
            current = candidate

    return current


def rollout_delta(path, policy, current, start):
    """Recompute only the section affected by one changed policy entry."""
    states = current.states[: start + 1]
    actions = current.actions[:start]
    costs = current.costs[:start]
    total = current.total

    for i in range(start, len(policy)):
        following = path[i + 2] if i + 2 < len(path) else None
        action, cost, new = choose(path[i], path[i + 1], following, states[-1], policy[i])
        actions.append(action)
        costs.append(cost)
        states.append(new)
        total += cost - current.costs[i]

        # The remaining policy is unchanged. Once states agree, reuse the suffix.
        if new == current.states[i + 1]:
            states.extend(current.states[i + 2 :])
            actions.extend(current.actions[i + 1 :])
            costs.extend(current.costs[i + 1 :])
            break

    return Plan(states, actions, costs, total)


# ==========================================================================
# 3. Common problem model and full evaluation
# ==========================================================================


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


class Plan(NamedTuple):
    states: list
    actions: list
    costs: list
    total: int


def rollout(path, initial, policy):
    """Evaluate the complete route from its starting state."""
    states = [initial]
    actions = []
    costs = []

    for i in range(len(policy)):
        following = path[i + 2] if i + 2 < len(path) else None
        action, cost, new = choose(path[i], path[i + 1], following, states[-1], policy[i])
        actions.append(action)
        costs.append(cost)
        states.append(new)

    return Plan(states, actions, costs, sum(costs))


# ==========================================================================
# 4. Common input/output
# ==========================================================================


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


def solve(steps, width, seed, seconds):
    started = time.perf_counter()
    n, m, k, limit = map(int, sys.stdin.readline().split())
    forward = [tuple(map(int, sys.stdin.readline().split())) for _ in range(m + 1)]
    path = forward[::-1]

    initial = initial_solution(path, k)
    plan = optimize(path, initial, random.Random(seed), steps, width, started + seconds)
    print(emit_forward(path, plan, k, limit))


def main():
    if sys.argv[1:] == ["ONLINE_JUDGE"]:
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=180)
    parser.add_argument("--width", type=int, default=24)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--seconds", type=float, default=1.55)
    args = parser.parse_args()
    if args.steps < 0 or args.width < 1 or args.seconds <= 0:
        parser.error("steps >= 0, width >= 1 and seconds > 0 are required")
    solve(args.steps, args.width, args.seed, args.seconds)


if __name__ == "__main__":
    main()
