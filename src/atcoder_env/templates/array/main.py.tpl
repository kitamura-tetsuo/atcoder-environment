# AI-assisted reusable template source:
# https://github.com/kitamura-tetsuo/atcoder-environment
"""Implement the solution to the selected problem using its actual input format."""

import sys
from typing import NamedTuple

# Increase the recursion limit for PyPy and CPython.
sys.setrecursionlimit(10**7)

# Fast input.
input = sys.stdin.readline


def inp() -> str:
    return input().rstrip("\r\n")


def ii() -> int:
    return int(input())


def mi():
    return map(int, input().split())


def li() -> list[int]:
    return list(map(int, input().split()))


def solve() -> str:
    # TODO: Parse the problem input and implement the optimized solution.
    return ""


if __name__ == "__main__":
    sys.stdout.write(solve())
