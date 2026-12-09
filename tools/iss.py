#!/usr/bin/env python3
"""Golden-model instruction-set simulator for RV32I + Zmmul + DOT4.

Uses the same memory map and hex images as the RTL testbench, and writes
register/memory dumps in the same format so the two can be diffed.
"""
import argparse
import sys

DATA_BASE = 0x1000_0000
DMEM_BYTES = 64 * 1024
SYS_BASE = 0xF000_0000
SYS_EXIT, SYS_PUTC, SYS_CYCLE, SYS_REPORT = 0x0, 0x4, 0x8, 0xC
MASK = 0xFFFF_FFFF


def sx(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def dot4(a, b):
    return sum(sx(a >> (8 * i), 8) * sx(b >> (8 * i), 8) for i in range(4)) & MASK


def load_hex(path):
    with open(path) as fh:
        return [int(l, 16) for l in fh if l.strip()]


class ISS:
    def __init__(self, imem, dmem_words):
        self.imem = imem
        self.mem = bytearray(DMEM_BYTES)
        for i, w in enumerate(dmem_words):
            self.mem[4 * i:4 * i + 4] = w.to_bytes(4, "little")
        self.x = [0] * 32
        self.pc = 0
        self.instret = 0
        self.exit_code = None
        self.reports = []
        self.out = []

    def _daddr(self, addr, size):
        off = addr - DATA_BASE
        if off < 0 or off + size > DMEM_BYTES:
            raise RuntimeError(f"data access out of range: 0x{addr:08x} at pc 0x{self.pc:08x}")
        return off

    def load(self, addr, size, signed):
        if addr >> 28 == 0xF:
            return self.instret if (addr & 0xF) == SYS_CYCLE else 0
        if addr >> 28 == 0x4:
            return 0
        off = self._daddr(addr, size)
        v = int.from_bytes(self.mem[off:off + size], "little")
        return sx(v, 8 * size) & MASK if signed else v

    def store(self, addr, size, val):
        if addr >> 28 == 0xF:
            reg = addr & 0xF
            if reg == SYS_EXIT:
                self.exit_code = val
            elif reg == SYS_PUTC:
                self.out.append(chr(val & 0xFF))
            elif reg == SYS_REPORT:
                self.reports.append(val)
            return
        if addr >> 28 == 0x4:
            return
        off = self._daddr(addr, size)
        self.mem[off:off + size] = (val & ((1 << (8 * size)) - 1)).to_bytes(size, "little")

    def step(self):
        if self.pc % 4 or self.pc // 4 >= len(self.imem):
            raise RuntimeError(f"pc out of program: 0x{self.pc:08x}")
        ins = self.imem[self.pc // 4]
        op, rd, f3 = ins & 0x7F, (ins >> 7) & 0x1F, (ins >> 12) & 7
        rs1, rs2, f7 = (ins >> 15) & 0x1F, (ins >> 20) & 0x1F, ins >> 25
        a, b = self.x[rs1], self.x[rs2]
        i_imm = sx(ins >> 20, 12)
        s_imm = sx(((ins >> 25) << 5) | ((ins >> 7) & 0x1F), 12)
        b_imm = sx((((ins >> 31) & 1) << 12) | (((ins >> 7) & 1) << 11) |
                   (((ins >> 25) & 0x3F) << 5) | (((ins >> 8) & 0xF) << 1), 13)
        j_imm = sx((((ins >> 31) & 1) << 20) | (((ins >> 12) & 0xFF) << 12) |
                   (((ins >> 20) & 1) << 11) | (((ins >> 21) & 0x3FF) << 1), 21)
        u_imm = ins & 0xFFFF_F000
        next_pc = (self.pc + 4) & MASK
        res = None

        if op == 0x33 and f7 == 0x01:
            sa, sb = sx(a, 32), sx(b, 32)
            res = [(a * b), (sa * sb) >> 32, (sa * b) >> 32, (a * b) >> 32][f3] if f3 < 4 else None
            if res is None:
                raise RuntimeError(f"unsupported M instruction 0x{ins:08x}")
        elif op in (0x33, 0x13):
            if op == 0x13:
                b = i_imm & MASK
                alt = f3 == 5 and f7 == 0x20
                if f3 in (1, 5):
                    b = rs2
            else:
                alt = f7 == 0x20
            sh = b & 0x1F
            res = {
                0: (a - b) if (op == 0x33 and alt) else (a + b),
                1: a << sh,
                2: int(sx(a, 32) < sx(b, 32)),
                3: int(a < b),
                4: a ^ b,
                5: (sx(a, 32) >> sh) if alt else (a >> sh),
                6: a | b,
                7: a & b,
            }[f3]
        elif op == 0x0B and f3 == 0 and f7 == 0:
            res = dot4(a, b)
        elif op == 0x03:
            size, signed = {0: (1, True), 1: (2, True), 2: (4, False), 4: (1, False), 5: (2, False)}[f3]
            res = self.load((a + i_imm) & MASK, size, signed)
        elif op == 0x23:
            self.store((a + s_imm) & MASK, {0: 1, 1: 2, 2: 4}[f3], b)
        elif op == 0x63:
            sa, sb = sx(a, 32), sx(b, 32)
            taken = {0: a == b, 1: a != b, 4: sa < sb, 5: sa >= sb, 6: a < b, 7: a >= b}[f3]
            if taken:
                next_pc = (self.pc + b_imm) & MASK
        elif op == 0x6F:
            res, next_pc = self.pc + 4, (self.pc + j_imm) & MASK
        elif op == 0x67:
            res, next_pc = self.pc + 4, (a + i_imm) & MASK & ~1
        elif op == 0x37:
            res = u_imm
        elif op == 0x17:
            res = self.pc + u_imm
        else:
            raise RuntimeError(f"illegal instruction 0x{ins:08x} at pc 0x{self.pc:08x}")

        if res is not None and rd:
            self.x[rd] = res & MASK
        self.pc = next_pc
        self.instret += 1

    def run(self, max_steps):
        while self.exit_code is None:
            if self.instret >= max_steps:
                raise RuntimeError("step limit reached")
            self.step()
        return self.exit_code


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("prefix", help="program prefix (<prefix>.imem.hex / .dmem.hex)")
    ap.add_argument("--regdump")
    ap.add_argument("--memdump")
    ap.add_argument("--memwords", type=int, default=64)
    ap.add_argument("--max-steps", type=int, default=5_000_000)
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()

    sim = ISS(load_hex(args.prefix + ".imem.hex"), load_hex(args.prefix + ".dmem.hex"))
    try:
        code = sim.run(args.max_steps)
    except RuntimeError as e:
        sys.exit(f"iss: {e}")
    if args.regdump:
        with open(args.regdump, "w") as fh:
            fh.writelines(f"x{i:<2} {sim.x[i]:08x}\n" for i in range(1, 32))
    if args.memdump:
        with open(args.memdump, "w") as fh:
            for i in range(args.memwords):
                w = int.from_bytes(sim.mem[4 * i:4 * i + 4], "little")
                fh.write(f"{DATA_BASE + 4 * i:08x} {w:08x}\n")
    if not args.quiet:
        if sim.out:
            print("".join(sim.out), end="")
        for i, r in enumerate(sim.reports):
            print(f"REPORT {i} {r}")
        print(f"EXIT {code} instret={sim.instret}")
    sys.exit(0 if code == 0 else 1)


if __name__ == "__main__":
    main()
