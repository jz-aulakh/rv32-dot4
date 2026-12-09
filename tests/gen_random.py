#!/usr/bin/env python3
"""Constrained-random program generator for RTL-vs-ISS differential testing.

Biases source registers toward recently written ones to stress forwarding,
load-use stalls and branch/jump flushes. x31 holds the data base; x30 is used
only by the final EXIT store.
"""
import argparse
import random

R = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and"]
I = ["addi", "slti", "sltiu", "xori", "ori", "andi"]
SH = ["slli", "srli", "srai"]
MUL = ["mul", "mulh", "mulhsu", "mulhu"]
BR = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
LOADS = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}
STORES = {"sb": 1, "sh": 2, "sw": 4}
EDGE = [0, 1, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x80808080, 0x7F7F7F7F, 0x01FF7F80]


class Gen:
    def __init__(self, seed, ext):
        self.r = random.Random(seed)
        self.ext = ext
        self.recent = []
        self.out = []
        self.labels = 0

    def dst(self):
        d = self.r.randint(1, 29)
        self.recent = (self.recent + [d])[-3:]
        return f"x{d}"

    def src(self):
        if self.recent and self.r.random() < 0.5:
            return f"x{self.r.choice(self.recent)}"
        return f"x{self.r.randint(0, 29)}"

    def label(self):
        self.labels += 1
        return f"L{self.labels}"

    def simple(self):
        r = self.r
        kinds = ["r", "i", "sh", "ld", "st", "u"] + (["mul", "dot4"] if self.ext else [])
        weights = [25, 20, 6, 12, 10, 3] + ([8, 12] if self.ext else [])
        k = r.choices(kinds, weights)[0]
        if k == "r":
            a, b = self.src(), self.src()
            return f"{r.choice(R)} {self.dst()}, {a}, {b}"
        if k == "i":
            a = self.src()
            return f"{r.choice(I)} {self.dst()}, {a}, {r.randint(-2048, 2047)}"
        if k == "sh":
            a = self.src()
            return f"{r.choice(SH)} {self.dst()}, {a}, {r.randint(0, 31)}"
        if k == "mul":
            a, b = self.src(), self.src()
            return f"{r.choice(MUL)} {self.dst()}, {a}, {b}"
        if k == "dot4":
            a, b = self.src(), self.src()
            return f"dot4 {self.dst()}, {a}, {b}"
        if k == "ld":
            op = r.choice(list(LOADS))
            off = r.randrange(0, 256, LOADS[op])
            return f"{op} {self.dst()}, {off}(x31)"
        if k == "st":
            op = r.choice(list(STORES))
            off = r.randrange(0, 256, STORES[op])
            return f"{op} {self.src()}, {off}(x31)"
        return f"{r.choice(['lui', 'auipc'])} {self.dst()}, {r.randint(0, 0xFFFFF)}"

    def block(self, n):
        for _ in range(n):
            self.out.append(self.simple())

    def control(self):
        r = self.r
        k = r.choice(["br", "br", "jal", "jalr"])
        lab = self.label()
        if k == "br":
            a, b = self.src(), self.src()
            self.out.append(f"{r.choice(BR)} {a}, {b}, {lab}")
        elif k == "jal":
            self.out.append(f"jal {self.dst()}, {lab}")
        else:
            base = self.dst()
            self.out += [f"auipc {base}, 0", f"jalr {self.dst()}, 12({base})", self.simple(), f"{lab}:"]
            return
        self.block(r.randint(1, 3))
        self.out.append(f"{lab}:")

    def program(self, length):
        r = self.r
        self.out += [".text", "_start:", "li x31, 0x10000000"]
        for i in range(1, 30):
            v = r.choice(EDGE) if r.random() < 0.3 else r.getrandbits(32)
            self.out.append(f"li x{i}, {v}")
        while len(self.out) < length:
            if r.random() < 0.12:
                self.control()
            else:
                self.out.append(self.simple())
        self.out += ["lui x30, 0xF0000", "sw x0, 0(x30)", "halt:", "j halt", ".data"]
        self.out += [f".word {r.getrandbits(32)}" for _ in range(64)]
        return "\n".join(self.out) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("seed", type=int)
    ap.add_argument("out")
    ap.add_argument("--length", type=int, default=400)
    ap.add_argument("--no-ext", action="store_true")
    a = ap.parse_args()
    with open(a.out, "w") as fh:
        fh.write(Gen(a.seed, not a.no_ext).program(a.length))
