# AI-assisted reusable example source:
# https://github.com/kitamura-tetsuo/atcoder-environment/tree/main/past_questions/ahc074
"""AHC074 educational comparison: five search methods, three assignment backends.

Only initial item patterns are used when designing sheets. Orders arrive online.
The objective used for design is a proxy; the actual score is measured separately.
"""
import argparse
from collections import deque
from functools import lru_cache
from itertools import combinations, permutations
import heapq
import math
import random
import sys

# Change these constants when submitting a standalone version.
METHOD = "greedy"
BACKEND = "ortools"  # none, scipy, ortools
STEPS = 8000
BEAM_WIDTH = 24
SEED = 42
SCALE = 10000

# A block consists of two windows and six sheets.
# -1 denotes a hole. Four singleton sheets guarantee all four displays.
SINGLETONS = ((0, -1), (1, -1), (-1, 0), (-1, 1))
FULL = ((0, 0), (0, 1), (1, 0), (1, 1))
TEMPLATES = tuple(pair + SINGLETONS for pair in combinations(FULL, 2))
STATES = tuple(permutations(range(6)))
STATE_ID = {s: i for i, s in enumerate(STATES)}


def display(state, sheets):
    a = b = -1
    visible = []
    for k in state:
        x, y = sheets[k]
        if (a == -1 and x != -1) or (b == -1 and y != -1):
            visible.append(k)
        if a == -1 and x != -1:
            a = x
        if b == -1 and y != -1:
            b = y
        if a != -1 and b != -1:
            break
    return 2 * a + b, visible


def build_policy(sheets):
    """Reverse multi-source BFS gives the shortest path to each display."""
    size = len(STATES)
    reverse = [[] for _ in STATES]
    colors = []
    for i, state in enumerate(STATES):
        color, visible = display(state, sheets)
        colors.append(color)
        for k in visible:
            old = state.index(k)
            rest = state[:old] + state[old + 1:]
            for d in range(6):
                if d == old:
                    continue
                dest = STATE_ID[rest[:d] + (k,) + rest[d:]]
                reverse[dest].append((i, k, d))

    distances = []
    layers = []
    for target in range(4):
        dist = [-1] * size
        q = deque()
        for i, color in enumerate(colors):
            if color == target:
                dist[i] = 0
                q.append(i)
        visited = []
        while q:
            dest = q.popleft()
            visited.append(dest)
            for src, k, d in reverse[dest]:
                if dist[src] == -1:
                    dist[src] = dist[dest] + 1
                    q.append(src)
        assert min(dist) >= 0 and max(dist) * 32 <= 384
        distances.append(dist)
        layers.append(visited)

    # Among shortest paths, prefer terminal states with lower expected
    # distance to the next uniformly random two-bit pattern.
    future = [sum(ds[i] for ds in distances) for i in range(size)]
    policies = []
    for target, dist in enumerate(distances):
        potential = [10**9] * size
        action = [None] * size
        for i in layers[target]:
            if dist[i] == 0:
                potential[i] = future[i]
            for src, k, d in reverse[i]:
                if dist[src] == dist[i] + 1 and potential[i] < potential[src]:
                    potential[src] = potential[i]
                    action[src] = (k, d, i)
        policies.append(action)

    # Sample reachable states under the actual online policy, not arbitrary
    # permutations. This is only a proxy for the true distribution of orders.
    rng = random.Random(12345)
    state = STATE_ID[tuple(range(6))]
    sums = [[0] * 4 for _ in range(4)]
    counts = [0] * 4
    for step in range(8192):
        src = colors[state]
        if step >= 128:
            counts[src] += 1
            for target in range(4):
                sums[src][target] += distances[target][state]
        target = rng.randrange(4)
        while policies[target][state] is not None:
            _, _, state = policies[target][state]
    transition = [[round(SCALE * sums[a][b] / max(1, counts[a]))
                   for b in range(4)] for a in range(4)]
    assert all(counts)
    return policies, transition


def pair_costs(patterns, transitions):
    """For each pair of windows, choose the best of six sheet templates."""
    n = len(patterns[0])
    p = len(patterns)
    masks = [sum((row[j] == '1') << i for i, row in enumerate(patterns))
             for j in range(n)]
    ones = [m.bit_count() for m in masks]
    cost = [[0] * n for _ in range(n)]
    template = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            both = (masks[i] & masks[j]).bit_count()
            cnt = (p - ones[i] - ones[j] + both,
                   ones[j] - both, ones[i] - both, both)
            # The next order is uniform among the P-1 other items.
            # Diagonal display costs are zero, even for different items.
            weights = [(a, b, cnt[a] * cnt[b])
                       for a in range(4) for b in range(4) if a != b]
            best, t = min((sum(w * tr[a][b] for a, b, w in weights), k)
                          for k, tr in enumerate(transitions))
            cost[i][j] = cost[j][i] = best
            # Store templates in the orientation i < j.
            template[i][j] = t
    return cost, template


def normalize_pair(a, b):
    return (a, b) if a < b else (b, a)


def evaluate(pairs, cost):
    return sum(cost[a][b] for a, b in pairs)


def greedy(cost):
    n = len(cost)
    edges = sorted((cost[i][j], i, j)
                   for i in range(n) for j in range(i + 1, n))
    used = set()
    pairs = []
    for _, a, b in edges:
        if a not in used and b not in used:
            used.update((a, b))
            pairs.append((a, b))
    return pairs


def linear_assignment(cost, backend):
    """Minimum-cost assignment on a fixed bipartition."""
    m = len(cost) // 2
    left = list(range(m))
    right = list(range(m, 2 * m))
    if backend == "scipy":
        from scipy.optimize import linear_sum_assignment
        matrix = [[cost[i][j] for j in right] for i in left]
        rows, cols = linear_sum_assignment(matrix)
        result = [(left[int(i)], right[int(j)]) for i, j in zip(rows, cols)]
    elif backend == "ortools":
        from ortools.graph.python import linear_sum_assignment
        solver = linear_sum_assignment.SimpleLinearSumAssignment()
        for i, a in enumerate(left):
            for j, b in enumerate(right):
                solver.add_arc_with_cost(i, j, cost[a][b])
        if solver.solve() != solver.OPTIMAL:
            raise RuntimeError("OR-Tools failed to find an optimal assignment")
        result = [(a, right[solver.right_mate(i)]) for i, a in enumerate(left)]
    else:
        raise ValueError(backend)
    return result


def initial_solution(cost, backend):
    if backend != "none":
        return linear_assignment(cost, backend)
    return greedy(cost)


def proposal(pairs, rng):
    """Reconnect two disjoint pairs in one of the other two ways."""
    i, j = rng.sample(range(len(pairs)), 2)
    a, b = pairs[i]
    c, d = pairs[j]
    if rng.randrange(2):
        c, d = d, c
    return i, j, normalize_pair(a, c), normalize_pair(b, d)


def hill_climb(base, cost, rng, steps):
    current = base[:]
    score = evaluate(current, cost)
    for _ in range(steps):
        i, j, p, q = proposal(current, rng)
        candidate = current[:]
        candidate[i], candidate[j] = p, q
        new_score = evaluate(candidate, cost)
        if new_score < score:
            current, score = candidate, new_score
    return current


def hill_climb_delta(base, cost, rng, steps):
    current = base[:]
    score = evaluate(current, cost)
    for _ in range(steps):
        i, j, p, q = proposal(current, rng)
        a, b = current[i]
        c, d = current[j]
        delta = (cost[p[0]][p[1]] + cost[q[0]][q[1]]
                 - cost[a][b] - cost[c][d])
        if delta < 0:
            current[i], current[j] = p, q
            score += delta
    assert score == evaluate(current, cost)
    return current


def simulated_annealing(base, cost, rng, steps):
    current = base[:]
    score = evaluate(current, cost)
    best, best_score = current[:], score
    # Scale the temperature to the typical change of the actual proxy.
    changes = []
    for _ in range(128):
        i, j, p, q = proposal(current, rng)
        a, b = current[i]
        c, d = current[j]
        changes.append(abs(cost[p[0]][p[1]] + cost[q[0]][q[1]]
                           - cost[a][b] - cost[c][d]))
    t0 = max(1, sorted(changes)[len(changes) // 2])
    t1 = max(1, t0 * 0.01)
    for step in range(steps):
        t = t0 * (t1 / t0) ** (step / max(1, steps - 1))
        i, j, p, q = proposal(current, rng)
        candidate = current[:]
        candidate[i], candidate[j] = p, q
        new_score = evaluate(candidate, cost)
        delta = new_score - score
        if delta <= 0 or rng.random() < math.exp(-delta / t):
            current, score = candidate, new_score
            if score < best_score:
                best, best_score = current[:], score
    return best


def beam_search(base, cost, width):
    n = len(cost)
    all_mask = (1 << n) - 1
    neighbors = [sorted((j for j in range(n) if j != i), key=cost[i].__getitem__)
                 for i in range(n)]

    @lru_cache(maxsize=None)
    def lower_bound(mask):
        # Every remaining vertex must be paired once; each edge is counted twice.
        total = 0
        bits = mask
        while bits:
            bit = bits & -bits
            i = bit.bit_length() - 1
            j = next(j for j in neighbors[i] if mask & (1 << j))
            total += cost[i][j]
            bits ^= bit
        return total // 2

    incumbent = evaluate(base, cost)
    best = base[:]
    # Each state stores the remaining windows, exact cost, and chosen pairs.
    beam = [(all_mask, 0, ())]
    for _ in range(n // 2):
        expanded = {}
        for mask, score, pairs in beam:
            i = (mask & -mask).bit_length() - 1
            js = [j for j in neighbors[i] if mask & (1 << j)][:8]
            for j in js:
                rest = mask ^ (1 << i) ^ (1 << j)
                new_score = score + cost[i][j]
                rank = new_score + lower_bound(rest)
                if rank >= incumbent:
                    continue
                new_pairs = pairs + (normalize_pair(i, j),)
                if rest == 0:
                    incumbent, best = new_score, list(new_pairs)
                    continue
                old = expanded.get(rest)
                if old is None or new_score < old[1]:
                    expanded[rest] = (rank, new_score, new_pairs)
        beam = [(mask, score, pairs) for mask, (_, score, pairs) in
                heapq.nsmallest(width, expanded.items(), key=lambda item: item[1][0])]
        if not beam:
            break
    return best


def optimize(cost, method, backend, steps, width, seed):
    base = initial_solution(cost, backend)
    rng = random.Random(seed)
    if method == "greedy":
        return base
    if method == "hill":
        return hill_climb(base, cost, rng, steps)
    if method == "anneal":
        return simulated_annealing(base, cost, rng, steps)
    if method == "beam":
        return beam_search(base, cost, width)
    if method == "delta":
        return hill_climb_delta(base, cost, rng, steps)
    raise ValueError(method)


class Solver:
    def __init__(self, patterns, method=METHOD, backend=BACKEND, steps=STEPS,
                 width=BEAM_WIDTH, seed=SEED):
        self.patterns = patterns
        self.n = len(patterns[0])
        assert self.n == 64, "This educational implementation targets the official dimensions"
        tables = [build_policy(sheets) for sheets in TEMPLATES]
        self.policies = [t[0] for t in tables]
        cost, template = pair_costs(patterns, [t[1] for t in tables])
        pairs = optimize(cost, method, backend, steps, width, seed)
        assert sorted(x for pair in pairs for x in pair) == list(range(self.n))
        self.proxy = evaluate(pairs, cost) / (SCALE * len(patterns) * (len(patterns) - 1))
        self.blocks = [(a, b, template[a][b]) for a, b in pairs]
        self.state = [STATE_ID[tuple(range(6))]] * len(pairs)
        self.sheets = []
        for a, b, t in self.blocks:
            for x, y in TEMPLATES[t]:
                row = ["."] * self.n
                if x != -1:
                    row[a] = str(x)
                if y != -1:
                    row[b] = str(y)
                self.sheets.append("".join(row))

    def order(self, request):
        """Execute one online request; every block is a contiguous stack."""
        pattern = self.patterns[request]
        ops = []
        for block, (a, b, t) in enumerate(self.blocks):
            target = 2 * int(pattern[a]) + int(pattern[b])
            state = self.state[block]
            policy = self.policies[t][target]
            offset = block * 6
            while policy[state] is not None:
                k, d, state = policy[state]
                ops.append((offset + k, offset + d))
            self.state[block] = state
        assert len(ops) <= 384
        return ops


def solve(method=METHOD, backend=BACKEND, steps=STEPS, width=BEAM_WIDTH, seed=SEED):
    n, k, p, r = map(int, input().split())
    assert (n, k, p, r) == (64, 192, 256, 1024)
    patterns = [input().strip() for _ in range(p)]
    solver = Solver(patterns, method, backend, steps, width, seed)
    print("\n".join(solver.sheets), flush=True)
    for _ in range(r):
        line = sys.stdin.readline()
        if not line or line.strip() == "-1":
            return
        ops = solver.order(int(line))
        sys.stdout.write(str(len(ops)) + "\n")
        sys.stdout.write("".join(f"{k} {d}\n" for k, d in ops))
        sys.stdout.flush()


if __name__ == "__main__":
    # AtCoder may execute this invocation during its compilation stage.
    if sys.argv[1:] == ["ONLINE_JUDGE"]:
        sys.exit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("greedy", "hill", "anneal", "beam", "delta"), default=METHOD)
    parser.add_argument("--backend", choices=("none", "scipy", "ortools"), default=BACKEND)
    parser.add_argument("--steps", type=int, default=STEPS)
    parser.add_argument("--width", type=int, default=BEAM_WIDTH)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    solve(args.method, args.backend, args.steps, args.width, args.seed)
