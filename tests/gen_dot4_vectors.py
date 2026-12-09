#!/usr/bin/env python3
"""Random + corner-case operand vectors for the DOT4 unit test ("a b expected" in hex)."""
import argparse
import random


def sx8(v):
    v &= 0xFF
    return v - 256 if v & 0x80 else v


def dot4(a, b):
    return sum(sx8(a >> (8 * i)) * sx8(b >> (8 * i)) for i in range(4)) & 0xFFFFFFFF


ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("out")
ap.add_argument("--count", type=int, default=20000)
ap.add_argument("--seed", type=int, default=1)
args = ap.parse_args()

rng = random.Random(args.seed)
corner_bytes = [0x00, 0x01, 0x7F, 0x80, 0x81, 0xFF]
vecs = [(int.from_bytes(bytes(rng.choice(corner_bytes) for _ in range(4)), "little"),
         int.from_bytes(bytes(rng.choice(corner_bytes) for _ in range(4)), "little")) for _ in range(2000)]
vecs += [(0x80808080, 0x80808080), (0x7F7F7F7F, 0x80808080), (0x7F7F7F7F, 0x7F7F7F7F)]
vecs += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(args.count)]
with open(args.out, "w") as fh:
    fh.writelines(f"{a:08x} {b:08x} {dot4(a, b):08x}\n" for a, b in vecs)
