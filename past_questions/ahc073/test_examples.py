"""Deterministic tests for the reverse move, facility model and delta evaluation."""

import itertools
import random
import unittest
from importlib import import_module

from benchmark import generate, verify

s = import_module("standalone.05_delta")
scipy = import_module("standalone.01_greedy_scipy")
ortools = import_module("standalone.01_greedy_ortools")
hill = import_module("standalone.02_hill")


class ExamplesTest(unittest.TestCase):
    def test_reverse_teleport(self):
        for p, c in itertools.product(itertools.product(range(5), repeat=2), repeat=2):
            q = s.align(p, c)
            mid = s.midpoint(q, c)
            self.assertTrue(all(0 <= v < 5 for v in q + mid))
            self.assertEqual(q, (2 * mid[0] - c[0], 2 * mid[1] - c[1]))
            self.assertLessEqual(s.dist(p, q), 2)

    def test_delta_equals_full(self):
        rng = random.Random(42)
        path = [tuple(map(int, line.split())) for line in generate(0).splitlines()[1:]][::-1]
        initial = s.initial_solution(path, 3)
        policy = [-1] * (len(path) - 1)
        plan = s.rollout(path, initial, policy)
        for _ in range(200):
            i = rng.randrange(len(policy))
            policy[i] = rng.randrange(-1, 4)
            incremental = s.rollout_delta(path, policy, plan, i)
            full = s.rollout(path, initial, policy)
            self.assertEqual(full, incremental)
            plan = incremental

    def test_hill_and_delta_agree(self):
        path = [tuple(map(int, line.split())) for line in generate(0).splitlines()[1:]][::-1]
        initial = s.initial_solution(path, 3)
        full = hill.optimize(path, initial, random.Random(42), 180, 24, float("inf"))
        delta = s.optimize(path, initial, random.Random(42), 180, 24, float("inf"))
        self.assertEqual(full, delta)

    def test_facility_model(self):
        points = [(0, 0), (1, 1), (2, 2), (3, 3), (9, 9), (9, 8)]
        fallback = s.greedy_facilities(points, 2)
        exact = min(s.facility_cost(points, cs) for cs in itertools.combinations(points, 2))
        for solve in (scipy.select_facilities, ortools.select_facilities):
            with self.subTest(solve=solve.__name__):
                selected = solve(points, 2, fallback)
                self.assertEqual(len(selected), 2)
                self.assertEqual(len(set(selected)), 2)
                self.assertEqual(s.facility_cost(points, selected), exact)

    def test_output(self):
        data = generate(1)
        path = [tuple(map(int, line.split())) for line in data.splitlines()[1:]][::-1]
        initial = s.initial_solution(path, 3)
        plan = s.rollout(path, initial, [-1] * (len(path) - 1))
        output = s.emit_forward(path, plan, 3, int(data.split()[3]))
        self.assertEqual(verify(data, output)[0], 150)

    def test_fallback(self):
        data = "5 1 3 1\n0 0\n0 1\n"
        path = [(0, 1), (0, 0)]
        initial = ((4, 4),) * 3
        plan = s.rollout(path, initial, [1])
        self.assertGreater(plan.total, 1)
        self.assertEqual(verify(data, s.emit_forward(path, plan, 3, 1)), (1, 1, 0, 2))


if __name__ == "__main__":
    unittest.main()
