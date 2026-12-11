# rv32-dot4: a custom int8 dot-product instruction for a 5-stage RISC-V core

`rv32-dot4` extends an existing 5-stage pipelined RV32I core (from a university course project, see [Credits](#credits)) with

* **Zmmul**: `mul`, `mulh`, `mulhsu`, `mulhu`
* **`dot4`**: a custom instruction that computes a 4-lane signed int8 dot product in one cycle

The extended core is verified in **Verilator** against a Python golden model, and it is benchmarked on an int8 matrix-vector product (GEMV), the inner loop of quantized neural-network inference.

| Result | Value |
|---|---|
| GEMV speed-up, `dot4` vs. best Zmmul kernel (16×64, unrolled) | **3.77×** fewer cycles (3.88× at 32×128) |
| Cycles per multiply-accumulate (MAC) | 5.62 → **1.49** |
| Random differential tests (RTL vs. golden ISS) | 1,100+ programs, 0 mismatches |
| DOT4 unit checks | 22,003 random/corner vectors + 262,144 exhaustive lane checks |
| Injected bugs (mutants) detected by the test suite | 8 / 8 |
| Bugs found and fixed in the original core | 4 (+1 lint clean-up) |
| Watchdog | feed and expiry → core-reset paths both tested, with waveforms ([below](#waveforms)) |

All numbers come from cycle-accurate RTL simulation (Verilator 5.052). There are no synthesis or timing results yet (see [Limitations](#limitations)).

---

## Contents

1. [Motivation](#motivation)
2. [The DOT4 instruction](#the-dot4-instruction)
3. [Microarchitecture](#microarchitecture)
4. [Verification](#verification)
5. [Waveforms](#waveforms)
6. [Benchmark](#benchmark)
7. [Getting started](#getting-started)
8. [Repository layout](#repository-layout)
9. [Tools](#tools)
10. [Bugs found in the base core](#bugs-found-in-the-base-core)
11. [Limitations](#limitations)
12. [Future work](#future-work)
13. [Credits](#credits)

---

## Motivation

Quantized neural networks spend most of their time in int8 multiply-accumulate loops. A plain RV32I core has no multiplier at all. With Zmmul it needs one `lb`, one `mul` and one `add` per MAC. The weights and activations are bytes, so a 32-bit register can hold four of them, and a single instruction can do four MACs at once.

This is the kind of *application-specific ISA extension* that RISC-V's reserved custom opcode space is meant for. A similar operation exists in the draft RISC-V P (packed-SIMD) extension (`smaqa`, which also accumulates). This project uses the non-accumulating form, because the base core's register file has two read ports only.

The goals were:

1. Add the instruction without disturbing the existing pipeline, hazard and forwarding logic.
2. Verify it, and the base core it lives in, with more than a single hand-checked waveform.
3. Measure the benefit honestly against a fair baseline (Zmmul, also unrolled), not only against a core without a multiplier.

---

## The DOT4 instruction

### Encoding

R-type, in the **custom-0** major opcode (`0001011`), which the RISC-V spec reserves for vendor extensions.

```
 31        25 24    20 19    15 14  12 11     7 6         0
+------------+--------+--------+------+--------+-----------+
|  0000000   |  rs2   |  rs1   | 000  |   rd   |  0001011  |   DOT4 rd, rs1, rs2
+------------+--------+--------+------+--------+-----------+
```

Other `funct3`/`funct7` values in custom-0 are reserved. The decoder treats them as no-ops that do not write `rd`.

### Semantics

```
rd = sext32( Σ_{i=0..3}  sext8(rs1[8i+7:8i]) × sext8(rs2[8i+7:8i]) )
```

Each product lies in [−16256, 16384]. The sum of four lies in [−65024, 65536], which fits in an 18-bit signed value, so the result is exact and is sign-extended to 32 bits. No saturation or overflow is possible.

Example: `rs1 = 0x01020304`, `rs2 = 0x01010101` → `rd = 1+2+3+4 = 10`.

### Assembler syntax

```asm
dot4 t3, t3, t4
```

[`tools/rvasm.py`](tools/rvasm.py) supports it natively. A GNU toolchain could emit it with `.insn r 0x0B, 0, 0, rd, rs1, rs2`; this is not tested here, because no RISC-V GCC was available.

---

## Microarchitecture

![rv32-dot4 block diagram](docs/architecture.svg)

The block diagram shows what this project adds to the base core:

* **New (orange):** `mul_unit` (Zmmul), `dot4_unit` (custom DOT4), the 3-way `ExSel` result mux in EX, the `ExSel` decode and its ID/EX pipeline bit, a memory-mapped cycle counter, and the whole verification and benchmark environment.
* **Modified or fixed (yellow):** the control logic (new decode), the ALU (SLT/SRA fixes), the watchdog (feed fix), the reset logic (polarity fix), the PC (limit removed), and both memories (hex loading through plusargs, memory map).
* **Unchanged (grey):** the register file, the immediate generator, the hazard/forwarding unit, branch compare and the writeback mux. The new results reuse the existing MEM/WB forwarding paths.

The base core is a classic 5-stage in-order pipeline:

```
        +-------+    +--------+    +---------------------------+    +--------+    +-----------+
 PC --> | FETCH | -> | DECODE | -> |          EXECUTE          | -> | MEMORY | -> | WRITEBACK |
        |  IMEM |    | ctrl   |    |  fwd muxes                |    |  DMEM  |    | result mux|
        +-------+    | RF rd  |    |   ├─ ALU ────────┐        |    |  WDT   |    +-----------+
                     | immgen |    |   ├─ mul_unit ───┼─ ExSel |    |  cycle |          |
                     +--------+    |   └─ dot4_unit ──┘   mux  |    +--------+          |
                         ^         |  branch comp / target     |        |               |
                         |         +---------------------------+        |               |
                         |               ^          ^   MEM fwd ────────┘               |
                         |               └──────────┴── WB fwd ─────────────────────────┘
                         └── RF write (negedge) ─────────────────────────────────────────┘
```

* **Hazards:** full forwarding from MEM and WB into EX, a one-cycle load-use stall, and branches/jumps resolved in EX with a two-instruction flush.
* **Register file:** written on the falling clock edge, so a decode-stage read in the same cycle sees the new value.

### What changed for the extension

| Stage | Change |
|---|---|
| Decode (`control_logic.sv`) | New 2-bit `ExSel` control: `00` ALU, `01` multiplier (R-type with `funct7 = 0000001`), `10` DOT4 (custom-0, `funct3 = 000`, `funct7 = 0`) |
| ID/EX register (`decode.sv`) | Carries `ExSelE`; cleared on stall or flush like every other control bit |
| Execute (`execute.sv`) | `mul_unit` and `dot4_unit` read the forwarded operands; a 3-way mux picks the EX result |
| Hazard / forwarding | **Unchanged.** The new results travel down the same `ALU_OpM → ALU_OpW` path as ALU results, so all forwarding cases work without new logic. The coverage counters confirm `dot4` with forwarded operands is exercised (1,507 times in 100 random programs). |

`dot4_unit` is four signed 8×8 multipliers followed by an adder tree, all combinational in EX, so the instruction has a latency of one cycle. On an FPGA or ASIC this sits in series with the forwarding muxes and would probably become the critical path. That has not been measured yet (see [Future work](#future-work)).

### Memory map

| Address | Device |
|---|---|
| `0x0000_0000` | Instruction memory, 16 KiB (`+imem=<hex>`) |
| `0x1000_0000` | Data memory, 64 KiB (`+dmem=<hex>`) |
| `0x4000_0000` | Watchdog timer: `CTRL` +0, `TIMEOUT` +4, `FEED` +8, `STATUS` +C |
| `0xF000_0000` | Simulation control: `EXIT` +0 (W), `PUTC` +4 (W), `CYCLE` +8 (R), `REPORT` +C (W) |

The testbench watches writes to `EXIT`, `PUTC` and `REPORT`. `CYCLE` is a free-running counter that lives in the data-memory block.

---

## Verification

Verification is layered. Every layer runs in `make test` and in CI.

| Layer | What | Where |
|---|---|---|
| Unit | DOT4 datapath: 22,003 vectors from an independent Python model (2,000 corner-byte combinations, edge words, 20,000 random), plus an exhaustive sweep of every int8 × int8 product in each lane (4 × 65,536) | `tb/tb_dot4_unit.sv`, `tests/gen_dot4_vectors.py` |
| Directed ISA | 77 self-checking cases: every RV32I ALU op incl. overflow/sign corner cases, all loads/stores and byte lanes, all 6 branch types taken and not taken, `jal`/`jalr` links, load-use, forwarding chains, `x0`, all Zmmul ops, DOT4 corners and DOT4 → DOT4 / load → DOT4 forwarding | `tests/gen_isa_test.py` |
| Peripheral | The watchdog must not expire while it is being fed; when it is *not* fed it must expire, reset the core (which reboots from PC 0) and return its own registers to their reset values | `tests/wdt_test.S`, `tests/wdt_expire_test.S` |
| Random differential | Constrained-random programs (ALU, Zmmul, DOT4, loads/stores, forward branches, `jal`, `auipc`+`jalr`) run on the RTL and on the golden ISS. All 31 registers and the data window must match exactly. Source registers favour recently written ones to provoke forwarding and stalls. | `tests/gen_random.py`, `tools/iss.py` |
| Assertions (SVA) | Bound into the pipeline: no simultaneous stall+flush; stall holds the PC; a flush produces a bubble; a load is never forwarded from MEM; `x0` stays zero | `tb/core_assertions.sv` |
| Mutation check | 8 bugs injected into a temporary copy of the repo; the suite must detect each one | `tests/mutate.py` |

### Random-test coverage (100 programs, `make random`)

```
stall=765 flush=2616 fwd_mem=8357 fwd_wb=5500 mul=2048 dot4=3250 dot4_fwd=1507
```

A longer campaign (`python3 tools/run.py random --seeds 1000 --start 1000`) also passed, 1000/1000:

```
stall=7864 flush=26326 fwd_mem=84343 fwd_wb=54057 mul=21229 dot4=31910 dot4_fwd=15028
```

### Mutation results (`python3 tests/mutate.py`)

```
load-use stall disabled                  killed by: isa, random, wdt
rs1 forwarding prefers WB over MEM       killed by: isa, random
DOT4 lane 3 treated as unsigned          killed by: unit, isa, random
DOT4 result truncated to 16 bits         killed by: unit, isa
MULHSU treated as MULHU                  killed by: isa, random
branch flush removed                     killed by: isa, random, wdt
watchdog FEED ignored                    killed by: wdt
watchdog reset never reaches the core    killed by: wdt
mutants killed: 8/8
```

The 16-bit truncation mutant survives 20 random programs. Random operands rarely produce a DOT4 sum outside ±32767, which is why the directed corner cases and the exhaustive unit test are needed.

### Is the golden model independent?

The ISS (`tools/iss.py`) was written for this project, so a shared misunderstanding of the spec could hide a bug in both models. To reduce that risk:

* The expected values in the directed test are computed separately by plain Python arithmetic in `gen_isa_test.py`, not by the ISS.
* The ISS itself must pass the directed test.
* The DOT4 unit vectors come from yet another short reference function.

The assembler's encodings were also checked against the base core's original hand-assembled Fibonacci program.

---

## Waveforms

The testbench can dump VCD waveforms from Verilator. `make waves` builds a tracing variant of the simulator (`build/trace/`), runs three programs, and writes:

* `build/waves/<name>.vcd`: the full dump (every signal in the design), for GTKWave
* `waves/<name>.gtkw`: a GTKWave save file with the signals shown below already selected
* `docs/waves/<name>.svg`: the snapshots below, rendered by [`tools/wave2svg.py`](tools/wave2svg.py)
* `docs/waves/gtkwave/<name>.png`: the same dumps opened in GTKWave itself (see [Checked in GTKWave](#checked-in-gtkwave))

```sh
make waves
gtkwave build/waves/wdt_expire_test.vcd waves/wdt_expire_test.gtkw
```

### Watchdog expiry resets the core (`tests/wdt_expire_test.S`)

The program arms the watchdog with `TIMEOUT = 40` and then stops feeding it. The counter runs down to 0, `expired`/`wdt_reset` pulse for one cycle, the registered request `wdt_rst_q` pulls the core reset `rst_final` low for one cycle, and the watchdog's own registers (`enable`, `TIMEOUT`) clear. The core then restarts at PC 0, finds the marker it left in data memory, checks the cleared registers, and exits with 0.

![Watchdog expiry waveform](docs/waves/wdt_expire_test.svg)

### Watchdog fed in time (`tests/wdt_test.S`)

With `TIMEOUT = 60`, software writes `FEED` every ~24 cycles (the `WDT.w_en` pulses). Each feed reloads the counter, so it never reaches 0 and `expired` stays low for the whole run.

![Watchdog feed waveform](docs/waves/wdt_test.svg)

### DOT4 in the pipeline (`tests/dot4_pipeline.S`)

`lw` → `dot4` triggers the one-cycle load-use stall (`Stall`). The operands then arrive through forwarding (`Forward_A/B`: `1` = from WB, `2` = from MEM). `ExSelE = 2` selects the DOT4 result in EX, and `DOT4.y` shows 10 and then 32518 = (−128)² + (−1)² + 127² + 2². The final `mul` gives 325280, which the program checks before it exits. The same program also runs on the golden ISS in `make isa`.

![DOT4 pipeline waveform](docs/waves/dot4_pipeline.svg)

### Checked in GTKWave

The SVGs above are drawn by our own script, so each VCD was also opened in GTKWave (v3.3.126) with its `.gtkw` save file, zoomed to the full run, and captured. All signals in the save files load from the dumps, and the GTKWave views show the same behaviour as the snapshots. To regenerate the screenshots (needs a display), run `make waves gtkwave-shots`. This uses [`tools/gtkwave_grab.tcl`](tools/gtkwave_grab.tcl).

**Watchdog expiry** (0 to 880 ns): `TIMEOUT` = 40, the counter runs 40 → 0, then `expired`, `wdt_reset` and `wdt_rst_q` pulse, `rst_final` drops for one cycle, `enable`/`TIMEOUT` clear, and the PC restarts from 0.

![Watchdog expiry in GTKWave](docs/waves/gtkwave/wdt_expire_test.png)

**Watchdog fed** (0 to 7.38 µs): `TIMEOUT` = 60, and every `w_en` feed reloads the counter (sawtooth). `expired`, `wdt_reset` stay low and `rst_final` stays high for the whole run.

![Watchdog feed in GTKWave](docs/waves/gtkwave/wdt_test.png)

**DOT4 in the pipeline** (0 to 310 ns): two `Stall` pulses (load-use), `ExSelE` = 2 on DOT4 instructions, `Forward_A/B` = 1/2, and `DOT4.y` = 10 and then 32518.

![DOT4 pipeline in GTKWave](docs/waves/gtkwave/dot4_pipeline.png)

---

## Benchmark

**Workload:** `y = W·x` with int8 `W` (rows × cols) and `x`, and int32 `y`. Five hand-written kernels run back to back on the same data ([`bench/gemv.S`](bench/gemv.S)):

| # | Kernel | Inner loop |
|---|---|---|
| 1 | RV32I, software multiply | 2×`lb`, call to a shift-and-add multiply (the `__mulsi3` algorithm a compiler would call) |
| 2 | Zmmul `mul` | 2×`lb`, `mul`, `add` per MAC |
| 3 | Zmmul `mul`, unrolled ×4 | 8×`lb`, 4×`mul`, 4×`add` per 4 MACs (the fair baseline) |
| 4 | DOT4 | 2×`lw`, `dot4`, `add` per 4 MACs |
| 5 | DOT4, unrolled ×4 | 8×`lw`, 4×`dot4`, 4×`add` per 16 MACs |

**Method:**

* Each kernel's cycle count is the difference between two reads of the `CYCLE` register, taken by the program itself on the RTL.
* Instruction counts come from the ISS, using the same program and the same reads. CPI = cycles / instructions.
* Every kernel's output is compared with the reference result computed in Python. Any mismatch makes the program exit non-zero and fails the run.

### Results: 16 × 64 (1,024 MACs), `make bench`

| Kernel | Cycles | Instructions | CPI | Cycles/MAC | Speed-up vs. Zmmul x4 |
|---|---:|---:|---:|---:|---:|
| RV32I, software multiply | 159014 | 113764 | 1.40 | 155.29 | 0.04x |
| Zmmul `mul` | 10357 | 8307 | 1.25 | 10.11 | 0.56x |
| Zmmul `mul`, unrolled x4 | 5750 | 5236 | 1.10 | 5.62 | 1.00x |
| DOT4 | 2678 | 2164 | 1.24 | 2.62 | 2.15x |
| DOT4, unrolled x4 | 1526 | 1396 | 1.09 | 1.49 | 3.77x |

### Results: 32 × 128 (4,096 MACs), `python3 tools/run.py bench --rows 32 --cols 128`

| Kernel | Cycles | Instructions | CPI | Cycles/MAC | Speed-up vs. Zmmul x4 |
|---|---:|---:|---:|---:|---:|
| RV32I, software multiply | 695206 | 497572 | 1.40 | 169.73 | 0.03x |
| Zmmul `mul` | 41189 | 32995 | 1.25 | 10.06 | 0.55x |
| Zmmul `mul`, unrolled x4 | 22758 | 20708 | 1.10 | 5.56 | 1.00x |
| DOT4 | 10470 | 8420 | 1.24 | 2.56 | 2.17x |
| DOT4, unrolled x4 | 5862 | 5348 | 1.10 | 1.43 | 3.88x |

### Interpretation

* **Where the gain comes from:** fewer instructions. Per 16 MACs, the unrolled Zmmul loop runs 4 × 20 = 80 instructions and the unrolled DOT4 loop runs 20. A word load fetches four operands at once, and one `dot4` replaces four `mul`s and three `add`s. The ideal ratio is therefore ~4×. The measured 3.77–3.88× is slightly lower because row setup and the per-row store are not reduced.
* **CPI barely changes** (1.09–1.10 for both unrolled loops), so the new instruction adds no stalls. Most remaining overhead is the 2-cycle taken-branch penalty, which the not-unrolled loops show clearly (CPI 1.24–1.25).
* **Against a core without a multiplier** the gain is around 100× (155 → 1.49 cycles/MAC). That comparison flatters the extension and is shown only for completeness. The fair baseline is the unrolled Zmmul kernel.
* **Not measured:** the area and clock-frequency cost of four multipliers in EX. A higher cycles-per-second budget could change the wall-clock picture. See [Future work](#future-work).

---

## Getting started

### Requirements

* [Verilator](https://verilator.org) 5.x with `--timing` support (tested with 5.052)
* Python ≥ 3.8 (standard library only)
* [GTKWave](https://gtkwave.sourceforge.net) (optional, to view the waveforms; `sudo apt install gtkwave`)
* GNU make, a C++ compiler

No RISC-V GCC is needed: programs are assembled by `tools/rvasm.py`.

### Commands

```sh
make test            # everything below except the mutation check (~25 s)
make unit            # DOT4 unit testbench
make isa             # directed ISA test + watchdog feed test + DOT4 pipeline program (RTL vs. ISS)
make wdt             # watchdog expiry -> core reset (RTL only; the ISS has no watchdog)
make random SEEDS=500
make bench           # prints the table, writes build/bench.md
make isa-rv32i random-rv32i   # same tests without the extensions
python3 tests/mutate.py       # mutation check (~1 min)
make waves           # VCD dumps for GTKWave + SVG snapshots (see Waveforms)
make gtkwave-shots   # PNG screenshots of those dumps taken in GTKWave (needs a display)
make lint            # verilator --lint-only -Wall on the RTL (unused-signal warnings waived)
```

Run your own program:

```sh
python3 tools/rvasm.py -o build/prog/hello my.S
build/core/Vtb_top +imem=build/prog/hello.imem.hex +dmem=build/prog/hello.dmem.hex
python3 tools/iss.py build/prog/hello        # same program on the golden model
```

A program ends by storing its exit code to `0xF000_0000` (0 = pass).

> **Paths containing spaces:** Verilator's generated makefiles cannot build in such a directory. The Makefile then puts Verilator's object files in `~/.cache/rv32-dot4` (override with `make OBJ=/some/path`) and copies the simulator into `build/`.

### Example output

```
dot4_unit: 22003 golden-model vectors + 262144 exhaustive lane checks, 0 errors
dot4_unit: PASS
PASS isa: rtl exit=0 iss exit=0 cycles=546 instret=520
PASS wdt_test: rtl exit=0 iss exit=0 cycles=731 instret=430
PASS dot4_pipeline: rtl exit=0 iss exit=0 cycles=24 instret=17
PASS wdt_expire_test: rtl exit=0 cycles=81 (watchdog reset at cycle 58)
random: 100/100 passed
coverage: stall=765 flush=2616 fwd_mem=8357 fwd_wb=5500 mul=2048 dot4=3250 dot4_fwd=1507
```

---

## Repository layout

```
rtl/                    synthesizable core (SystemVerilog)
  pipelinetop.sv          top level, stage wiring, watchdog reset
  fetch.sv  decode.sv  execute.sv  memory.sv  writeback.sv
  control_logic.sv        main decoder (+ ExSel for Zmmul / DOT4)
  data_hazard_unit.sv     forwarding, load-use stall, flush
  ALU.sv  branch_comp.sv  imm_gen.sv  register_file.sv  program_counter.sv
  mul_unit.sv             Zmmul             (new)
  dot4_unit.sv            DOT4 datapath     (new)
  instruction_memory.sv  data_memory.sv  watchdog_timer.sv
tb/
  tb_top.sv               system testbench: loads hex, handles EXIT/PUTC/REPORT, dumps state, +trace VCD
  tb_dot4_unit.sv         unit testbench
  core_assertions.sv      SVA + event counters, bound into pipelinetop
tools/
  rvasm.py                assembler (RV32I + Zmmul + DOT4, pseudo-instructions)
  iss.py                  golden-model instruction-set simulator
  run.py                  test / benchmark driver (RTL vs. ISS, or RTL only with optional trace)
  wave2svg.py             VCD -> SVG snapshots + GTKWave save files
  gtkwave_grab.tcl        GTKWave script used by `make gtkwave-shots`
tests/
  gen_isa_test.py         directed self-checking ISA test generator
  gen_random.py           constrained-random program generator
  gen_dot4_vectors.py     unit-test vectors
  wdt_test.S              watchdog feed test
  wdt_expire_test.S       watchdog expiry -> core reset test
  dot4_pipeline.S         short DOT4 stall/forwarding program (used for the waveform)
  mutate.py               mutation check
waves/                  GTKWave save files (*.gtkw)
docs/architecture.svg   block diagram (base core vs. additions)
docs/waves/             waveform snapshots (SVG); gtkwave/ holds GTKWave screenshots (PNG)
bench/
  gemv.S                  five GEMV kernels + driver
  gen_gemv_data.py        random operands + reference result
.github/workflows/ci.yml  CI: make test + mutation check
```

---

## Tools

**`rvasm.py`** is a two-pass assembler that outputs `<prefix>.imem.hex` and `<prefix>.dmem.hex`.

* **Instructions:** all of RV32I except `fence`/`ecall`/`ebreak`/CSRs, plus Zmmul and `dot4`.
* **Pseudo-instructions:** `li la mv not neg nop j jr ret call beqz bnez bgt ble bgtu bleu`.
* **Directives:** `.text .data .word .half .byte .space .align .equ`.
* **Expressions:** labels and `.equ` names with `+ - * << >>`.

**`iss.py`** executes the same hex images with the same memory map. It counts retired instructions and writes register/memory dumps in the testbench's format, so `run.py` can diff them line by line. Reads of `CYCLE` return the retired-instruction count, which is how the benchmark gets instruction counts.

---

## Bugs found in the base core

The base core comes from a computer-architecture course project by Ibraheem Hasnain, Aneeq ur Rehman and Agha Mushaf Raza (see [Credits](#credits)). Running it under the new flow exposed these bugs. The original code is preserved in the first commit, and the fixes are in the commit "Fix bugs in the base core" (`git log`):

| Bug | Symptom | Found by |
|---|---|---|
| `SLT`/`SLTI` computed `(a−b)[31]` | Wrong when the subtraction overflows, e.g. `slt(0x7FFFFFFF, −1) = 1` | Directed test 7; 10/20 random programs failed before the fixes |
| `SRA`/`SRAI` used `>>>` on an unsigned operand | Arithmetic shift behaved as a logical shift | Directed test 16 |
| Watchdog `FEED` lost when enabled | The countdown assignment overrode the feed in the same clock cycle, so the watchdog always expired | `tests/wdt_test.S` (expired after 71 cycles) |
| Watchdog reset polarity | `rst \| wdt_reset` on an active-low reset, so a watchdog reset never reset the core | Code review; now covered by `tests/wdt_expire_test.S` (the original line is a mutant in `tests/mutate.py`) |
| Program-counter limit | PC saturated at byte 348, which blocked longer programs | Code review (removed in the infrastructure commit) |

The infrastructure changes (hex loading via plusargs instead of hard-coded Windows paths, memory map, larger memories) are in a separate commit.

---

## Limitations

* **No synthesis results.** Area, f<sub>max</sub> and power of the DOT4 and Zmmul units are unknown. The speed-ups are in cycles, not seconds.
* **Hand-written assembly kernels.** There is no compiler integration yet.
* **No accumulate form.** `dot4` writes `rd` and needs a separate `add`, because the register file has two read ports.
* **Missing ISA features.** No CSRs, exceptions, `fence` or `ecall`, so the official `riscv-tests`/`riscv-arch-test` suites cannot run unmodified.
* **Self-written golden model.** See [Is the golden model independent?](#is-the-golden-model-independent).
* **Watchdog interrupt.** `wdt_irq` (CTRL bit 1) is not tested, because the core has no interrupt handling to connect it to.
* **Behavioural memories.** The memories are asynchronous-read arrays and are not FPGA block-RAM friendly as written.
* **CI not yet run.** The workflow has not run on GitHub yet; it uses Ubuntu's Verilator package (5.020), while local testing used 5.052.

## Future work

1. **Synthesis:** Yosys + OpenROAD/LibreLane on the IHP SG13G2 open PDK, to report area and f<sub>max</sub> with and without the extensions, and pipeline the multiplier if it becomes the critical path.
2. **Accumulating `dot4a`:** read `rd` as a third source (third read port, or a dedicated accumulator) to remove the extra `add`.
3. **Compiler path:** emit DOT4 from C with `.insn` / inline assembly, and run a small quantized-inference kernel (e.g. one convolution layer).
4. **Formal checking:** prove `dot4_unit` equivalent to a reference model, and check the forwarding properties with SymbiYosys.
5. **Coprocessor variant:** move DOT4 into a coprocessor behind the CORE-V eXtension Interface (CV-X-IF).

## Credits

* **Base 5-stage RV32I core and watchdog peripheral:** taken from the EE-321 Computer Architecture and Organization course project *Design and Verification of a Watchdog Timer Extension for RV32I Processor* by Ibraheem Hasnain, Aneeq ur Rehman and Agha Mushaf Raza, [github.com/MushafRaza/Watchdog-Timer-Extension-for-RV32I-Processor](https://github.com/MushafRaza/Watchdog-Timer-Extension-for-RV32I-Processor). The 16 files in `rtl/` of the first commit are identical to that repository; all later changes to them are listed in [Bugs found in the base core](#bugs-found-in-the-base-core) and [What changed for the extension](#what-changed-for-the-extension).
* **Added in this repository:** the Zmmul and DOT4 extensions, the Verilator flow, assembler, golden ISS, all tests, assertions, the mutation check, the benchmark, and the base-core fixes. Author: Muhammad Jahan Zaib.

License: [to be chosen before publishing].
