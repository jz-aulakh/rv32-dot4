#!/usr/bin/env python3
"""Minimal two-pass assembler for RV32I + Zmmul + the custom DOT4 instruction.

Output: <prefix>.imem.hex and <prefix>.dmem.hex (one 32-bit little-endian word per line).
"""
import argparse
import re
import sys

TEXT_BASE = 0x0000_0000
DATA_BASE = 0x1000_0000

ABI = ["zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1",
       "a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7",
       "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11",
       "t3", "t4", "t5", "t6"]
REGS = {f"x{i}": i for i in range(32)}
REGS.update({n: i for i, n in enumerate(ABI)})
REGS["fp"] = 8

R_OPS = {  # name: (opcode, funct3, funct7)
    "add": (0x33, 0, 0x00), "sub": (0x33, 0, 0x20), "sll": (0x33, 1, 0x00),
    "slt": (0x33, 2, 0x00), "sltu": (0x33, 3, 0x00), "xor": (0x33, 4, 0x00),
    "srl": (0x33, 5, 0x00), "sra": (0x33, 5, 0x20), "or": (0x33, 6, 0x00),
    "and": (0x33, 7, 0x00),
    "mul": (0x33, 0, 0x01), "mulh": (0x33, 1, 0x01),
    "mulhsu": (0x33, 2, 0x01), "mulhu": (0x33, 3, 0x01),
    "dot4": (0x0B, 0, 0x00),
}
I_OPS = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT_I = {"slli": (1, 0x00), "srli": (5, 0x00), "srai": (5, 0x20)}
LOADS = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORES = {"sb": 0, "sh": 1, "sw": 2}
BRANCHES = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}
SWAPPED = {"bgt": "blt", "ble": "bge", "bgtu": "bltu", "bleu": "bgeu"}


class AsmError(Exception):
    pass


def fits12(v):
    return -2048 <= v <= 2047


def hi_lo(v):
    v &= 0xFFFF_FFFF
    lo = v & 0xFFF
    if lo >= 0x800:
        lo -= 0x1000
    hi = ((v - lo) >> 12) & 0xFFFFF
    return hi, lo


class Assembler:
    def __init__(self):
        self.syms = {}
        self.equ = {}

    def eval(self, expr, required=True):
        s = expr.strip()
        toks = re.findall(r"0[xX][0-9a-fA-F]+|\d+|[A-Za-z_.][A-Za-z0-9_.]*", s)
        names = sorted({t for t in toks if not t[0].isdigit()}, key=len, reverse=True)
        for n in names:
            if n in self.equ:
                val = self.equ[n]
            elif n in self.syms:
                val = self.syms[n]
            elif not required:
                return None
            else:
                raise AsmError(f"undefined symbol '{n}'")
            s = re.sub(rf"(?<![A-Za-z0-9_.]){re.escape(n)}(?![A-Za-z0-9_.])", str(val), s)
        if not re.fullmatch(r"[0-9a-fA-Fx+\-*/()<>&|~ ]*", s):
            raise AsmError(f"bad expression '{expr}'")
        return int(eval(s, {"__builtins__": {}}, {}))

    @staticmethod
    def reg(tok):
        t = tok.strip()
        if t not in REGS:
            raise AsmError(f"bad register '{tok}'")
        return REGS[t]

    def mem_operand(self, tok):
        m = re.fullmatch(r"\s*(.*)\((\w+)\)\s*", tok)
        if not m:
            raise AsmError(f"bad memory operand '{tok}'")
        off = self.eval(m.group(1)) if m.group(1).strip() else 0
        return off, self.reg(m.group(2))

    def expand(self, op, a, pc, final):
        """Return a list of (mnemonic, args) real instructions."""
        n = len(a)
        if op == "nop":
            return [("addi", ["x0", "x0", "0"])]
        if op == "mv":
            return [("addi", [a[0], a[1], "0"])]
        if op == "not":
            return [("xori", [a[0], a[1], "-1"])]
        if op == "neg":
            return [("sub", [a[0], "x0", a[1]])]
        if op == "li":
            v = self.eval(a[1])
            if fits12(v):
                return [("addi", [a[0], "x0", str(v)])]
            hi, lo = hi_lo(v)
            out = [("lui", [a[0], str(hi)])]
            if lo:
                out.append(("addi", [a[0], a[0], str(lo)]))
            return out
        if op == "la":
            v = self.eval(a[1], required=final)
            hi, lo = hi_lo(v if v is not None else 0)
            return [("lui", [a[0], str(hi)]), ("addi", [a[0], a[0], str(lo)])]
        if op == "j":
            return [("jal", ["x0", a[0]])]
        if op == "jal" and n == 1:
            return [("jal", ["ra", a[0]])]
        if op == "call":
            return [("jal", ["ra", a[0]])]
        if op == "jr":
            return [("jalr", ["x0", f"0({a[0]})"])]
        if op == "jalr" and n == 1:
            return [("jalr", ["ra", f"0({a[0]})"])]
        if op == "ret":
            return [("jalr", ["x0", "0(ra)"])]
        if op == "beqz":
            return [("beq", [a[0], "x0", a[1]])]
        if op == "bnez":
            return [("bne", [a[0], "x0", a[1]])]
        if op in SWAPPED:
            return [(SWAPPED[op], [a[1], a[0], a[2]])]
        return [(op, a)]

    def size_of(self, op, a):
        if op == "li":
            v = self.eval(a[1])
            if fits12(v):
                return 4
            return 4 if hi_lo(v)[1] == 0 else 8
        if op == "la":
            return 8
        return 4

    def encode(self, op, a, pc):
        if op in R_OPS:
            opc, f3, f7 = R_OPS[op]
            rd, rs1, rs2 = (self.reg(x) for x in a)
            return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opc
        if op in I_OPS:
            rd, rs1 = self.reg(a[0]), self.reg(a[1])
            imm = self.eval(a[2])
            if not fits12(imm):
                raise AsmError(f"immediate out of range: {imm}")
            return ((imm & 0xFFF) << 20) | (rs1 << 15) | (I_OPS[op] << 12) | (rd << 7) | 0x13
        if op in SHIFT_I:
            f3, f7 = SHIFT_I[op]
            rd, rs1, sh = self.reg(a[0]), self.reg(a[1]), self.eval(a[2])
            if not 0 <= sh < 32:
                raise AsmError(f"shift amount out of range: {sh}")
            return (f7 << 25) | (sh << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | 0x13
        if op in LOADS:
            rd = self.reg(a[0])
            off, rs1 = self.mem_operand(a[1])
            if not fits12(off):
                raise AsmError(f"offset out of range: {off}")
            return ((off & 0xFFF) << 20) | (rs1 << 15) | (LOADS[op] << 12) | (rd << 7) | 0x03
        if op in STORES:
            rs2 = self.reg(a[0])
            off, rs1 = self.mem_operand(a[1])
            if not fits12(off):
                raise AsmError(f"offset out of range: {off}")
            off &= 0xFFF
            return ((off >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (STORES[op] << 12) | ((off & 0x1F) << 7) | 0x23
        if op in BRANCHES:
            rs1, rs2 = self.reg(a[0]), self.reg(a[1])
            off = self.eval(a[2]) - pc
            if off % 2 or not -4096 <= off <= 4094:
                raise AsmError(f"branch target out of range: {off}")
            o = off & 0x1FFF
            return (((o >> 12) & 1) << 31) | (((o >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15) | \
                   (BRANCHES[op] << 12) | (((o >> 1) & 0xF) << 8) | (((o >> 11) & 1) << 7) | 0x63
        if op == "jal":
            rd = self.reg(a[0])
            off = self.eval(a[1]) - pc
            if off % 2 or not -(1 << 20) <= off < (1 << 20):
                raise AsmError(f"jal target out of range: {off}")
            o = off & 0x1FFFFF
            return (((o >> 20) & 1) << 31) | (((o >> 1) & 0x3FF) << 21) | (((o >> 11) & 1) << 20) | \
                   (((o >> 12) & 0xFF) << 12) | (rd << 7) | 0x6F
        if op == "jalr":
            rd = self.reg(a[0])
            off, rs1 = self.mem_operand(a[1])
            return ((off & 0xFFF) << 20) | (rs1 << 15) | (rd << 7) | 0x67
        if op in ("lui", "auipc"):
            rd, imm = self.reg(a[0]), self.eval(a[1])
            if not 0 <= imm <= 0xFFFFF:
                raise AsmError(f"20-bit immediate out of range: {imm}")
            return (imm << 12) | (rd << 7) | (0x37 if op == "lui" else 0x17)
        raise AsmError(f"unknown instruction '{op}'")

    @staticmethod
    def parse(lines):
        out = []
        for fname, lineno, raw in lines:
            line = re.split(r"#|//", raw, maxsplit=1)[0].strip()
            while True:
                m = re.match(r"^([A-Za-z_.][A-Za-z0-9_.]*):\s*(.*)$", line)
                if not m:
                    break
                out.append((fname, lineno, "label", m.group(1), []))
                line = m.group(2)
            if not line:
                continue
            parts = line.split(None, 1)
            op = parts[0].lower()
            args = [x.strip() for x in parts[1].split(",")] if len(parts) > 1 else []
            out.append((fname, lineno, "op", op, args))
        return out

    def data_size(self, op, args, addr):
        if op == ".word":
            return 4 * len(args)
        if op == ".half":
            return 2 * len(args)
        if op == ".byte":
            return len(args)
        if op == ".space":
            return self.eval(args[0])
        if op == ".align":
            al = 1 << self.eval(args[0])
            return (-addr) % al
        raise AsmError(f"unknown directive '{op}'")

    def assemble(self, lines):
        items = self.parse(lines)
        for final in (False, True):
            if final:
                text, data = {}, bytearray()
            pc = {"text": TEXT_BASE, "data": DATA_BASE}
            sec = "text"
            for fname, lineno, kind, op, args in items:
                try:
                    if kind == "label":
                        if not final:
                            if op in self.syms:
                                raise AsmError(f"duplicate label '{op}'")
                            self.syms[op] = pc[sec]
                        continue
                    if op in (".text", ".data"):
                        sec = op[1:]
                        continue
                    if op in (".globl", ".global", ".section"):
                        continue
                    if op in (".equ", ".set"):
                        self.equ[args[0]] = self.eval(args[1])
                        continue
                    if op.startswith("."):
                        if sec == "text" and op != ".align":
                            raise AsmError("data directives are only allowed in .data")
                        n = self.data_size(op, args, pc[sec])
                        if final and sec == "data":
                            if op in (".word", ".half", ".byte"):
                                w = {".word": 4, ".half": 2, ".byte": 1}[op]
                                for x in args:
                                    data += (self.eval(x) & ((1 << (8 * w)) - 1)).to_bytes(w, "little")
                            else:
                                data += bytes(n)
                        if final and sec == "text" and n % 4:
                            raise AsmError(".align in .text must keep 4-byte alignment")
                        if final and sec == "text":
                            for k in range(0, n, 4):
                                text[pc[sec] + k] = 0x00000013
                        pc[sec] += n
                        continue
                    if sec != "text":
                        raise AsmError("instructions must be in .text")
                    if not final:
                        pc[sec] += self.size_of(op, args)
                        continue
                    for mop, margs in self.expand(op, args, pc[sec], final):
                        text[pc[sec]] = self.encode(mop, margs, pc[sec])
                        pc[sec] += 4
                except (AsmError, IndexError, ValueError) as e:
                    raise AsmError(f"{fname}:{lineno}: {e}") from None
        words = [text.get(TEXT_BASE + 4 * i, 0x00000013) for i in range((pc["text"] - TEXT_BASE) // 4)]
        data += bytes((-len(data)) % 4)
        dwords = [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]
        return words, dwords


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-o", "--out", required=True, help="output prefix")
    ap.add_argument("sources", nargs="+")
    args = ap.parse_args()
    lines = []
    for f in args.sources:
        with open(f) as fh:
            lines += [(f, i + 1, l) for i, l in enumerate(fh)]
    try:
        text, data = Assembler().assemble(lines)
    except AsmError as e:
        sys.exit(f"rvasm: {e}")
    for suffix, words in (("imem", text), ("dmem", data or [0])):
        with open(f"{args.out}.{suffix}.hex", "w") as fh:
            fh.writelines(f"{w:08x}\n" for w in words)


if __name__ == "__main__":
    main()
