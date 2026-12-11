# rv32-dot4: Verification

[← back to README](../README.md)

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

## Waveforms

The testbench can dump VCD waveforms from Verilator. `make waves` builds a tracing variant of the simulator (`build/trace/`), runs three programs, and writes:

* `build/waves/<name>.vcd`: the full dump (every signal in the design), for GTKWave
* `waves/<name>.gtkw`: a GTKWave save file with the signals shown below already selected
* `docs/waves/<name>.svg`: the snapshots below, rendered by [`tools/wave2svg.py`](../tools/wave2svg.py)
* `docs/waves/gtkwave/<name>.png`: the same dumps opened in GTKWave itself (see [Checked in GTKWave](#checked-in-gtkwave))

```sh
make waves
gtkwave build/waves/wdt_expire_test.vcd waves/wdt_expire_test.gtkw
```

### Watchdog expiry resets the core (`tests/wdt_expire_test.S`)

The program arms the watchdog with `TIMEOUT = 40` and then stops feeding it. The counter runs down to 0, `expired`/`wdt_reset` pulse for one cycle, the registered request `wdt_rst_q` pulls the core reset `rst_final` low for one cycle, and the watchdog's own registers (`enable`, `TIMEOUT`) clear. The core then restarts at PC 0, finds the marker it left in data memory, checks the cleared registers, and exits with 0.

![Watchdog expiry waveform](waves/wdt_expire_test.svg)

### Watchdog fed in time (`tests/wdt_test.S`)

With `TIMEOUT = 60`, software writes `FEED` every ~24 cycles (the `WDT.w_en` pulses). Each feed reloads the counter, so it never reaches 0 and `expired` stays low for the whole run.

![Watchdog feed waveform](waves/wdt_test.svg)

### DOT4 in the pipeline (`tests/dot4_pipeline.S`)

`lw` → `dot4` triggers the one-cycle load-use stall (`Stall`). The operands then arrive through forwarding (`Forward_A/B`: `1` = from WB, `2` = from MEM). `ExSelE = 2` selects the DOT4 result in EX, and `DOT4.y` shows 10 and then 32518 = (−128)² + (−1)² + 127² + 2². The final `mul` gives 325280, which the program checks before it exits. The same program also runs on the golden ISS in `make isa`.

![DOT4 pipeline waveform](waves/dot4_pipeline.svg)

### Checked in GTKWave

The SVGs above are drawn by our own script, so each VCD was also opened in GTKWave (v3.3.126) with its `.gtkw` save file, zoomed to the full run, and captured. All signals in the save files load from the dumps, and the GTKWave views show the same behaviour as the snapshots. To regenerate the screenshots (needs a display), run `make waves gtkwave-shots`. This uses [`tools/gtkwave_grab.tcl`](../tools/gtkwave_grab.tcl).

**Watchdog expiry** (0 to 880 ns): `TIMEOUT` = 40, the counter runs 40 → 0, then `expired`, `wdt_reset` and `wdt_rst_q` pulse, `rst_final` drops for one cycle, `enable`/`TIMEOUT` clear, and the PC restarts from 0.

![Watchdog expiry in GTKWave](waves/gtkwave/wdt_expire_test.png)

**Watchdog fed** (0 to 7.38 µs): `TIMEOUT` = 60, and every `w_en` feed reloads the counter (sawtooth). `expired`, `wdt_reset` stay low and `rst_final` stays high for the whole run.

![Watchdog feed in GTKWave](waves/gtkwave/wdt_test.png)

**DOT4 in the pipeline** (0 to 310 ns): two `Stall` pulses (load-use), `ExSelE` = 2 on DOT4 instructions, `Forward_A/B` = 1/2, and `DOT4.y` = 10 and then 32518.

![DOT4 pipeline in GTKWave](waves/gtkwave/dot4_pipeline.png)
