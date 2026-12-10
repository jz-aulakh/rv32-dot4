#!/usr/bin/env python3
"""Mutation check: inject known bugs into a temporary copy of the repo and
confirm that the test suite detects ("kills") each one."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MUTANTS = [
    ("load-use stall disabled", "rtl/data_hazard_unit.sv",
     "Stall = 1'b1;", "Stall = 1'b0;"),
    ("rs1 forwarding prefers WB over MEM", "rtl/data_hazard_unit.sv",
     "if (((RS1E == RDM) && w_enM) && (RS1E != 5'b00000) ) begin\n            Forward_A = 2'b10;\n"
     "        end\n        else if ( ((RS1E == RDW) && w_enW) && (RS1E != 5'b00000) ) begin\n"
     "            Forward_A = 2'b01;",
     "if (((RS1E == RDW) && w_enW) && (RS1E != 5'b00000) ) begin\n            Forward_A = 2'b01;\n"
     "        end\n        else if ( ((RS1E == RDM) && w_enM) && (RS1E != 5'b00000) ) begin\n"
     "            Forward_A = 2'b10;"),
    ("DOT4 lane 3 treated as unsigned", "rtl/dot4_unit.sv",
     "prod[i] = $signed(a[8*i +: 8]) * $signed(b[8*i +: 8]);",
     "prod[i] = (i == 3) ? 16'($signed({1'b0, a[31:24]}) * $signed({1'b0, b[31:24]}))"
     " : $signed(a[8*i +: 8]) * $signed(b[8*i +: 8]);"),
    ("DOT4 result truncated to 16 bits", "rtl/dot4_unit.sv",
     "y = {{14{sum[17]}}, sum};", "y = {{16{sum[15]}}, sum[15:0]};"),
    ("MULHSU treated as MULHU", "rtl/mul_unit.sv",
     "(funct3 == 3'b001 || funct3 == 3'b010) & a[31]", "(funct3 == 3'b001) & a[31]"),
    ("branch flush removed", "rtl/data_hazard_unit.sv",
     "Flush = PC_Mux;", "Flush = 1'b0;"),
    ("watchdog FEED ignored", "rtl/watchdog_timer.sv",
     "if (w_en && addr == WDT_FEED) begin", "if (1'b0) begin"),
    ("watchdog reset never reaches the core", "rtl/pipelinetop.sv",
     "assign rst_final = rst & ~wdt_rst_q;", "assign rst_final = rst | wdt_reset;"),
]


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True).returncode == 0


def main():
    killed = 0
    for name, path, old, new in MUTANTS:
        with tempfile.TemporaryDirectory(prefix="rv32dot4-mut-") as tmp:
            dst = os.path.join(tmp, "repo")
            shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("build", ".git"))
            f = os.path.join(dst, path)
            src = open(f).read()
            if old not in src:
                sys.exit(f"mutant '{name}': pattern not found in {path}")
            open(f, "w").write(src.replace(old, new, 1))
            env = ["OBJ=" + os.path.join(tmp, "obj")]
            if not run(["make", "sim"] + env, dst):
                result = "killed (build)"
            else:
                caught = [t for t, cmd in [
                    ("unit", ["make", "unit"] + env),
                    ("isa", [sys.executable, "tools/run.py", "isa"]),
                    ("random", [sys.executable, "tools/run.py", "random", "--seeds", "20"]),
                    ("wdt", [sys.executable, "tools/run.py", "prog", "tests/wdt_test.S"]),
                    ("wdt", [sys.executable, "tools/run.py", "rtl", "tests/wdt_expire_test.S",
                             "--plusarg", "+expect_wdt_reset"]),
                ] if not run(cmd, dst)]
                result = f"killed by: {', '.join(dict.fromkeys(caught))}" if caught else "SURVIVED"
            killed += result.startswith("killed")
            print(f"{name:<40} {result}")
    print(f"mutants killed: {killed}/{len(MUTANTS)}")
    sys.exit(0 if killed == len(MUTANTS) else 1)


if __name__ == "__main__":
    main()
