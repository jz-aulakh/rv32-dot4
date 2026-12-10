#!/usr/bin/env python3
"""Test/benchmark driver: assemble -> RTL (Verilator) + golden ISS -> compare."""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build")
SIM = os.path.join(BUILD, "core", "Vtb_top")
PY = sys.executable


def sh(cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if check and r.returncode:
        sys.exit(f"command failed: {' '.join(cmd)}\n{r.stdout}{r.stderr}")
    return r


def assemble(name, sources):
    prefix = os.path.join(BUILD, "prog", name)
    os.makedirs(os.path.dirname(prefix), exist_ok=True)
    sh([PY, "tools/rvasm.py", "-o", prefix] + sources)
    return prefix


COV = {}


def run_rtl(prefix, memwords=64):
    r = sh([SIM, f"+imem={prefix}.imem.hex", f"+dmem={prefix}.dmem.hex",
            f"+regdump={prefix}.rtl.reg", f"+memdump={prefix}.rtl.mem", f"+memwords={memwords}"], check=False)
    m = re.search(r"EXIT (\d+) cycles=(\d+)", r.stdout)
    if not m:
        return None, None, [], r.stdout + r.stderr
    reports = [int(x) for x in re.findall(r"REPORT \d+ (-?\d+)", r.stdout)]
    for k, v in re.findall(r"(\w+)=(\d+)", (re.search(r"COV (.*)", r.stdout) or [None, ""])[1]):
        COV[k] = COV.get(k, 0) + int(v)
    if "Assertion failed" in r.stdout + r.stderr:
        print(r.stdout[-1500:] + r.stderr[-1500:])
        return None, None, [], "assertion failed"
    return int(m.group(1)), int(m.group(2)), reports, r.stdout


def run_iss(prefix, memwords=64):
    r = sh([PY, "tools/iss.py", prefix, "--regdump", f"{prefix}.iss.reg",
            "--memdump", f"{prefix}.iss.mem", "--memwords", str(memwords)], check=False)
    m = re.search(r"EXIT (\d+) instret=(\d+)", r.stdout)
    if not m:
        sys.exit(f"ISS failed on {prefix}:\n{r.stdout}{r.stderr}")
    reports = [int(x) for x in re.findall(r"REPORT \d+ (-?\d+)", r.stdout)]
    return int(m.group(1)), int(m.group(2)), reports


def diff(prefix, kind):
    a = open(f"{prefix}.rtl.{kind}").read().split("\n")
    b = open(f"{prefix}.iss.{kind}").read().split("\n")
    return [f"  rtl: {x:<20} iss: {y}" for x, y in zip(a, b) if x != y]


def compare(name, prefix, memwords=64, verbose=False):
    code, cycles, _, log = run_rtl(prefix, memwords)
    icode, instret, _ = run_iss(prefix, memwords)
    if code is None:
        print(f"FAIL {name}: RTL did not exit\n{log[-2000:]}")
        return False
    bad = diff(prefix, "reg") + diff(prefix, "mem")
    ok = code == 0 and icode == 0 and not bad
    print(f"{'PASS' if ok else 'FAIL'} {name}: rtl exit={code} iss exit={icode} "
          f"cycles={cycles} instret={instret}" + (f" mismatches={len(bad)}" if bad else ""))
    if bad and verbose:
        print("\n".join(bad[:20]))
    return ok


def cmd_isa(args):
    src = os.path.join(BUILD, "isa.S")
    sh([PY, "tests/gen_isa_test.py", src] + (["--no-ext"] if args.no_ext else []))
    return compare("isa", assemble("isa", [src]), verbose=True)


def cmd_prog(args):
    ok = True
    for src in args.sources:
        name = os.path.splitext(os.path.basename(src))[0]
        ok &= compare(name, assemble(name, [src]), verbose=True)
    return ok


def cmd_rtl(args):
    """RTL only (no ISS): for programs the golden model cannot run, and for waveform dumps."""
    sim = os.path.join(ROOT, args.sim) if args.sim else SIM
    ok = True
    for src in args.sources:
        name = os.path.splitext(os.path.basename(src))[0]
        prefix = assemble(name, [src])
        cmd = [sim, f"+imem={prefix}.imem.hex", f"+dmem={prefix}.dmem.hex"] + args.plusargs
        if args.trace:
            os.makedirs(os.path.join(ROOT, args.trace), exist_ok=True)
            cmd.append(f"+trace={os.path.join(args.trace, name)}.vcd")
        r = sh(cmd, check=False)
        m = re.search(r"EXIT (\d+) cycles=(\d+)", r.stdout)
        passed = bool(m) and m.group(1) == "0" and "Assertion failed" not in r.stdout + r.stderr
        resets = re.findall(r"WATCHDOG RESET at cycle (\d+)", r.stdout)
        events = (f"watchdog reset at cycle {resets[0]}" + (f", {len(resets)} in total" if len(resets) > 1 else "")
                  if resets else "")
        print(f"{'PASS' if passed else 'FAIL'} {name}: rtl exit={m.group(1) if m else None} "
              f"cycles={m.group(2) if m else None}" + (f" ({events})" if events else ""))
        if not passed:
            print("\n".join(r.stdout.splitlines()[-15:]) + r.stderr[-1500:])
        ok &= passed
    return ok


def cmd_random(args):
    fails = 0
    for seed in range(args.start, args.start + args.seeds):
        src = os.path.join(BUILD, "prog", f"rand_{seed}.S")
        os.makedirs(os.path.dirname(src), exist_ok=True)
        sh([PY, "tests/gen_random.py", str(seed), src, "--length", str(args.length)]
           + (["--no-ext"] if args.no_ext else []))
        if not compare(f"random seed={seed}", assemble(f"rand_{seed}", [src]), verbose=args.verbose):
            fails += 1
    print(f"random: {args.seeds - fails}/{args.seeds} passed")
    print("coverage: " + " ".join(f"{k}={v}" for k, v in COV.items()))
    return fails == 0


def cmd_bench(args):
    data = os.path.join(BUILD, "gemv_data.S")
    sh([PY, "bench/gen_gemv_data.py", data, "--rows", str(args.rows), "--cols", str(args.cols)])
    prefix = assemble("gemv", [data, "bench/gemv.S"])
    code, _, cyc, log = run_rtl(prefix)
    icode, _, ins = run_iss(prefix)
    if code != 0 or icode != 0:
        print(f"FAIL bench: rtl exit={code} iss exit={icode} (exit = number of wrong outputs)\n{log[-1500:]}")
        return False
    names = ["RV32I, software multiply", "Zmmul `mul`", "Zmmul `mul`, unrolled x4",
             "DOT4", "DOT4, unrolled x4"]
    macs = args.rows * args.cols
    base = cyc[2]
    lines = [f"int8 GEMV, {args.rows}x{args.cols} matrix ({macs} MACs); all outputs match the Python reference.",
             "", "| Kernel | Cycles | Instructions | CPI | Cycles/MAC | Speed-up vs. Zmmul x4 |",
             "|---|---:|---:|---:|---:|---:|"]
    for n, c, i in zip(names, cyc, ins):
        lines.append(f"| {n} | {c} | {i} | {c / i:.2f} | {c / macs:.2f} | {base / c:.2f}x |")
    out = "\n".join(lines)
    print(out)
    with open(os.path.join(BUILD, "bench.md"), "w") as fh:
        fh.write(out + "\n")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("isa")
    p.add_argument("--no-ext", action="store_true")
    p = sub.add_parser("prog")
    p.add_argument("sources", nargs="+")
    p = sub.add_parser("rtl")
    p.add_argument("sources", nargs="+")
    p.add_argument("--sim", help="simulator binary, relative to the repo (default build/core/Vtb_top)")
    p.add_argument("--trace", metavar="DIR", help="dump <DIR>/<name>.vcd (needs the trace build)")
    p.add_argument("--plusarg", dest="plusargs", action="append", default=[])
    p = sub.add_parser("random")
    p.add_argument("--seeds", type=int, default=50)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--length", type=int, default=400)
    p.add_argument("--no-ext", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    p = sub.add_parser("bench")
    p.add_argument("--rows", type=int, default=16)
    p.add_argument("--cols", type=int, default=64)
    args = ap.parse_args()
    if not os.path.exists(SIM):
        sys.exit("RTL simulator not built: run 'make sim' first")
    ok = {"isa": cmd_isa, "prog": cmd_prog, "rtl": cmd_rtl, "random": cmd_random, "bench": cmd_bench}[args.cmd](args)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
