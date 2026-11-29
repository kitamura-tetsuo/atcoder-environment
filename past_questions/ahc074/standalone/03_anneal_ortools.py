# AI-assisted reusable example source:
# https://github.com/kitamura-tetsuo/atcoder-environment/tree/main/past_questions/ahc074
"""AHC074: anneal / ortools — readable standalone example."""

import argparse
import math
import random
import sys
from collections import deque
from itertools import combinations, permutations

# ==========================================================================
# 1. Initial solution (compare library backends)
# ==========================================================================


def initial_solution(cost):
    # Solve the same minimum-cost assignment on a fixed bipartition.
    from ortools.graph.python import linear_sum_assignment

    m = len(cost) // 2
    left = list(range(m))
    right = list(range(m, 2 * m))
    solver = linear_sum_assignment.SimpleLinearSumAssignment()
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            solver.add_arc_with_cost(i, j, cost[a][b])
    if solver.solve() != solver.OPTIMAL:
        raise RuntimeError("OR-Tools failed to find an optimal assignment")
    return [(a, right[solver.right_mate(i)]) for i, a in enumerate(left)]


# ==========================================================================
# 2. Search algorithm (compare heuristic methods)
# ==========================================================================


def optimize(base, cost, rng, steps, width):
    current = base[:]
    score = evaluate(current, cost)

    best, best_score = current[:], score

    # Estimate a useful starting temperature using the same neighborhood.
    changes = []
    for _ in range(128):
        i, j, p, q = proposal(current, rng)
        candidate = current[:]
        candidate[i], candidate[j] = p, q
        changes.append(abs(evaluate(candidate, cost) - score))
    t0 = max(1, sorted(changes)[len(changes) // 2])
    t1 = max(1, t0 * 0.01)

    for step in range(steps):
        # Reconnect two pairs.
        i, j, p, q = proposal(current, rng)
        candidate = current[:]
        candidate[i], candidate[j] = p, q

        # Re-evaluate every pair.
        new_score = evaluate(candidate, cost)
        delta = new_score - score

        # Cool the temperature and sometimes accept worsening moves.
        temperature = t0 * (t1 / t0) ** (step / max(1, steps - 1))
        if delta <= 0 or rng.random() < math.exp(-delta / temperature):
            current, score = candidate, new_score
            if score < best_score:
                best, best_score = current[:], score

    return best


def proposal(pairs, rng):
    """Reconnect two disjoint pairs in one of the other two ways."""
    i, j = rng.sample(range(len(pairs)), 2)
    a, b = pairs[i]
    c, d = pairs[j]
    if rng.randrange(2):
        c, d = d, c
    return i, j, normalize_pair(a, c), normalize_pair(b, d)


def normalize_pair(a, b):
    return (a, b) if a < b else (b, a)


# ==========================================================================
# 3. Common problem model and evaluation
# ==========================================================================

SCALE = 10000

# A block consists of two windows and six sheets.
# -1 denotes a hole. Four singleton sheets guarantee all four displays.
SINGLETONS = ((0, -1), (1, -1), (-1, 0), (-1, 1))
FULL = ((0, 0), (0, 1), (1, 0), (1, 1))
TEMPLATES = tuple(pair + SINGLETONS for pair in combinations(FULL, 2))
STATES = tuple(permutations(range(6)))
STATE_ID = {s: i for i, s in enumerate(STATES)}


def evaluate(pairs, cost):
    return sum(cost[a][b] for a, b in pairs)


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
            rest = state[:old] + state[old + 1 :]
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
            for src, _, _ in reverse[dest]:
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
    transition = [
        [round(SCALE * sums[a][b] / max(1, counts[a])) for b in range(4)] for a in range(4)
    ]
    assert all(counts)
    return policies, transition


def pair_costs(patterns, transitions):
    """For each pair of windows, choose the best of six sheet templates."""
    n = len(patterns[0])
    p = len(patterns)
    masks = [sum((row[j] == "1") << i for i, row in enumerate(patterns)) for j in range(n)]
    ones = [m.bit_count() for m in masks]
    cost = [[0] * n for _ in range(n)]
    template = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            both = (masks[i] & masks[j]).bit_count()
            cnt = (p - ones[i] - ones[j] + both, ones[j] - both, ones[i] - both, both)
            # The next order is uniform among the P-1 other items.
            # Diagonal display costs are zero, even for different items.
            weights = [(a, b, cnt[a] * cnt[b]) for a in range(4) for b in range(4) if a != b]
            best, t = min(
                (sum(w * tr[a][b] for a, b, w in weights), k) for k, tr in enumerate(transitions)
            )
            cost[i][j] = cost[j][i] = best
            # Store templates in the orientation i < j.
            template[i][j] = t
    return cost, template


# ==========================================================================
# 4. Common input/output
# ==========================================================================


class Solver:
    def __init__(self, patterns, steps, width, seed):
        self.patterns = patterns
        self.n = len(patterns[0])
        assert self.n == 64, "This educational implementation targets the official dimensions"
        tables = [build_policy(sheets) for sheets in TEMPLATES]
        self.policies = [t[0] for t in tables]
        cost, template = pair_costs(patterns, [t[1] for t in tables])
        base = initial_solution(cost)
        pairs = optimize(base, cost, random.Random(seed), steps, width)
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


def solve(steps, width, seed):
    n, k, p, r = map(int, input().split())
    assert (n, k, p, r) == (64, 192, 256, 1024)
    patterns = [input().strip() for _ in range(p)]
    solver = Solver(patterns, steps, width, seed)
    print("\n".join(solver.sheets), flush=True)
    for _ in range(r):
        line = sys.stdin.readline()
        if not line or line.strip() == "-1":
            return
        ops = solver.order(int(line))
        sys.stdout.write(str(len(ops)) + "\n")
        sys.stdout.write("".join(f"{k} {d}\n" for k, d in ops))
        sys.stdout.flush()


def main():
    if sys.argv[1:] == ["ONLINE_JUDGE"]:
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=8000)
    parser.add_argument("--width", type=int, default=24)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    solve(args.steps, args.width, args.seed)


if __name__ == "__main__":
    main()
