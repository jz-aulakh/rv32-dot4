#!/usr/bin/env python3
"""Generate the directed, self-checking ISA test (writes test number to EXIT on failure)."""
import argparse

M = 0xFFFF_FFFF


def s32(v):
    v &= M
    return v - (1 << 32) if v >> 31 else v


def sx8(v):
    v &= 0xFF
    return v - 256 if v >> 7 else v


def dot4_ref(a, b):
    return sum(sx8(a >> (8 * i)) * sx8(b >> (8 * i)) for i in range(4)) & M


RR = [
    ("add", 5, 10, 15), ("add", 0x7FFFFFFF, 1, 0x80000000), ("sub", 5, 10, -5),
    ("sll", 1, 31, 0x80000000), ("sll", 1, 33, 2),
    ("slt", -1, 1, 1), ("slt", 0x7FFFFFFF, -1, 0), ("slt", 0x80000000, 1, 1), ("slt", 1, 0x80000000, 0),
    ("sltu", 1, -1, 1), ("sltu", -1, 1, 0),
    ("xor", 0xF0F0F0F0, 0xFF00FF00, 0x0FF00FF0), ("or", 0xF0F0F0F0, 0x0F, 0xF0F0F0FF),
    ("and", 0xF0F0F0F0, 0xFF00FF00, 0xF000F000),
    ("srl", 0x80000000, 31, 1), ("sra", 0x80000000, 31, -1), ("sra", 0x80000000, 4, 0xF8000000),
    ("sra", 0x40000000, 4, 0x04000000),
]
RI = [
    ("addi", 5, -1, 4), ("slti", -5, -4, 1), ("slti", 0x80000000, 1, 1), ("sltiu", 1, -1, 1),
    ("xori", 0xFF, -1, 0xFFFFFF00), ("ori", 0x100, 0x0F, 0x10F), ("andi", 0xFFFF, 0x7F0, 0x7F0),
    ("slli", 3, 4, 48), ("srli", 0x80000000, 4, 0x08000000), ("srai", 0x80000000, 4, 0xF8000000),
]
MUL = [
    ("mul", 7, -3, -21), ("mul", 0x10000, 0x10000, 0), ("mulh", -1, -1, 0), ("mulh", 0x80000000, 2, -1),
    ("mulhu", 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFE), ("mulhsu", -1, 0xFFFFFFFF, -1),
]
DOT4 = [(a, b) for a, b in [
    (0x01020304, 0x01010101), (0x80808080, 0x80808080), (0x7F7F7F7F, 0x80808080),
    (0xFF00FF00, 0x01FF01FF), (0x12345678, 0x9ABCDEF0), (0x00000000, 0xFFFFFFFF),
]]


class Gen:
    def __init__(self):
        self.lines, self.n = [], 0

    def emit(self, *ls):
        self.lines += [f"    {l}" for l in ls]

    def check(self, reg, expect):
        self.n += 1
        self.emit(f"li a0, {self.n}", f"li t6, {expect & M}", f"bne {reg}, t6, fail")


def build(ext):
    g = Gen()
    g.lines += [".text", "_start:"]
    for op, a, b, e in RR + (MUL if ext else []):
        g.emit(f"li t0, {a & M}", f"li t1, {b & M}", f"{op} t2, t0, t1")
        g.check("t2", e)
    for op, a, imm, e in RI:
        g.emit(f"li t0, {a & M}", f"{op} t2, t0, {imm}")
        g.check("t2", e)
    if ext:
        for a, b in DOT4:
            g.emit(f"li t0, {a}", f"li t1, {b}", "dot4 t2, t0, t1")
            g.check("t2", dot4_ref(a, b))
        g.emit("li t0, 0x01010101", "li t1, 0x02020202", "dot4 t2, t0, t1", "dot4 t3, t2, t1")
        g.check("t3", dot4_ref(8, 0x02020202))
        g.emit("la s0, buf", "li t0, 0x05FB0A81", "sw t0, 0(s0)", "lw t1, 0(s0)", "dot4 t2, t1, t1")
        g.check("t2", dot4_ref(0x05FB0A81, 0x05FB0A81))

    g.emit("lui t2, 0x12345")
    g.check("t2", 0x12345000)
    g.lines.append("auipc_here:")
    g.emit("auipc t2, 0", "la t3, auipc_here")
    g.emit("li a0, 999", "bne t2, t3, fail")

    g.emit("la s0, buf", "li t0, 0x8899AABB", "sw t0, 0(s0)")
    for op, off, e in [("lw", 0, 0x8899AABB), ("lb", 0, -69), ("lbu", 0, 0xBB), ("lb", 3, -120),
                       ("lbu", 2, 0x99), ("lh", 0, -21829), ("lhu", 2, 0x8899), ("lh", 2, -30567)]:
        g.emit(f"{op} t2, {off}(s0)")
        g.check("t2", e)
    g.emit("li t0, 0x11", "sb t0, 1(s0)", "li t0, 0x2233", "sh t0, 2(s0)", "lw t2, 0(s0)")
    g.check("t2", 0x223311BB)

    g.emit("li t0, 41", "sw t0, 4(s0)", "lw t1, 4(s0)", "addi t2, t1, 1")
    g.check("t2", 42)
    g.emit("lw t1, 4(s0)", "add t2, t1, t1")
    g.check("t2", 82)
    g.emit("li t0, 1", "addi t0, t0, 1", "addi t0, t0, 1", "add t2, t0, t0")
    g.check("t2", 6)
    g.emit("li t0, 77", "sw t0, 8(s0)", "lw t2, 8(s0)")
    g.check("t2", 77)
    g.emit("addi x0, x0, 5", "mv t2, x0")
    g.check("t2", 0)

    for i, (op, a, b, taken) in enumerate([
        ("beq", 3, 3, 1), ("beq", 3, 4, 0), ("bne", 3, 4, 1), ("bne", 3, 3, 0),
        ("blt", -1, 1, 1), ("blt", 1, -1, 0), ("bge", 1, -1, 1), ("bge", -1, 1, 0), ("bge", 5, 5, 1),
        ("bltu", 1, -1, 1), ("bltu", -1, 1, 0), ("bgeu", -1, 1, 1), ("bgeu", 1, -1, 0),
    ]):
        g.emit(f"li t0, {a & M}", f"li t1, {b & M}", "li t2, 0", f"{op} t0, t1, br_{i}", "li t2, 1")
        g.lines.append(f"br_{i}:")
        g.check("t2", 0 if taken else 1)
    g.emit("li t0, 9", "sw t0, 12(s0)", "lw t1, 12(s0)", "li t2, 0", "beq t1, t0, ldbr", "li t2, 1")
    g.lines.append("ldbr:")
    g.check("t2", 0)

    g.emit("li t2, 0", "jal t1, jal_tgt")
    g.lines.append("jal_link:")
    g.emit("li t2, 1", "j jal_done")
    g.lines.append("jal_tgt:")
    g.emit("la t3, jal_link", "li a0, 998", "bne t1, t3, fail")
    g.lines.append("jal_done:")
    g.check("t2", 0)
    g.emit("la t0, jr_tgt", "jalr t1, 4(t0)")
    g.lines.append("jr_link:")
    g.emit("li a0, 997", "j fail")
    g.lines.append("jr_tgt:")
    g.emit("j fail", "li t2, 5", "la t3, jr_link", "li a0, 996", "bne t1, t3, fail")
    g.check("t2", 5)

    g.lines += ["pass:", "    li t0, 0xF0000000", "    sw x0, 0(t0)", "    j pass",
                "fail:", "    li t0, 0xF0000000", "    sw a0, 0(t0)", "    j fail",
                ".data", "buf:", "    .space 64"]
    return "\n".join(g.lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--no-ext", action="store_true", help="RV32I only (no Zmmul / DOT4)")
    a = ap.parse_args()
    with open(a.out, "w") as fh:
        fh.write(build(not a.no_ext))
