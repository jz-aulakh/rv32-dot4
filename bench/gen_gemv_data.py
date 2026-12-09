#!/usr/bin/env python3
"""Random int8 GEMV operands and the int32 reference result, as assembler data."""
import argparse
import random

KERNELS = 5

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("out")
ap.add_argument("--rows", type=int, default=16)
ap.add_argument("--cols", type=int, default=64)
ap.add_argument("--seed", type=int, default=2026)
a = ap.parse_args()
if a.cols % 16:
    raise SystemExit("cols must be a multiple of 16 (unrolled DOT4 kernel)")

rng = random.Random(a.seed)
W = [[rng.randint(-128, 127) for _ in range(a.cols)] for _ in range(a.rows)]
x = [rng.randint(-128, 127) for _ in range(a.cols)]
y = [sum(w * v for w, v in zip(row, x)) for row in W]

lines = [f".equ ROWS, {a.rows}", f".equ COLS, {a.cols}", f".equ NKERNELS, {KERNELS}", ".data", ".align 2", "W:"]
lines += [".byte " + ", ".join(str(v) for v in row) for row in W]
lines += [".align 2", "X:", ".byte " + ", ".join(str(v) for v in x), ".align 2", "YREF:"]
lines += [f".word {v}" for v in y]
lines += [".align 2", "Y:", f".space {4 * a.rows * KERNELS}"]
with open(a.out, "w") as fh:
    fh.write("\n".join(lines) + "\n")
