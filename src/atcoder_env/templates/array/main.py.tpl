# AI-assisted reusable template source:
# https://github.com/kitamura-tetsuo/atcoder-environment
"""Implement the solution to the selected problem using its actual input format."""

import sys
from typing import NamedTuple

# 再帰上限の引き上げ（PyPy/CPython 共通でよく使う設定）
sys.setrecursionlimit(10**7)

# 高速入力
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
    raise NotImplementedError("Implement main.py for this problem before testing.")


if __name__ == "__main__":
    sys.stdout.write(solve())
