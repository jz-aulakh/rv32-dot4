# rv32-dot4: Design

[← back to README](../README.md)

## Motivation

Quantized neural networks spend most of their time in int8 multiply-accumulate loops. A plain RV32I core has no multiplier at all. With Zmmul it needs one `lb`, one `mul` and one `add` per MAC. The weights and activations are bytes, so a 32-bit register can hold four of them, and a single instruction can do four MACs at once.

This is the kind of *application-specific ISA extension* that RISC-V's reserved custom opcode space is meant for. A similar operation exists in the draft RISC-V P (packed-SIMD) extension (`smaqa`, which also accumulates). This project uses the non-accumulating form, because the base core's register file has two read ports only.

The goals were:

1. Add the instruction without disturbing the existing pipeline, hazard and forwarding logic.
2. Verify it, and the base core it lives in, with more than a single hand-checked waveform.
3. Measure the benefit honestly against a fair baseline (Zmmul, also unrolled), not only against a core without a multiplier.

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

[`tools/rvasm.py`](../tools/rvasm.py) supports it natively. A GNU toolchain could emit it with `.insn r 0x0B, 0, 0, rd, rs1, rs2`; this is not tested here, because no RISC-V GCC was available.

## Microarchitecture

![rv32-dot4 block diagram](architecture.svg)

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

## Bugs found in the base core

The base core comes from a computer-architecture course project by Ibraheem Hasnain, Aneeq ur Rehman and Agha Mushaf Raza (see [Credits](../README.md#credits)). Running it under the new flow exposed these bugs. The original code is preserved in the first commit, and the fixes are in the commit "Fix bugs in the base core" (`git log`):

| Bug | Symptom | Found by |
|---|---|---|
| `SLT`/`SLTI` computed `(a−b)[31]` | Wrong when the subtraction overflows, e.g. `slt(0x7FFFFFFF, −1) = 1` | Directed test 7; 10/20 random programs failed before the fixes |
| `SRA`/`SRAI` used `>>>` on an unsigned operand | Arithmetic shift behaved as a logical shift | Directed test 16 |
| Watchdog `FEED` lost when enabled | The countdown assignment overrode the feed in the same clock cycle, so the watchdog always expired | `tests/wdt_test.S` (expired after 71 cycles) |
| Watchdog reset polarity | `rst \| wdt_reset` on an active-low reset, so a watchdog reset never reset the core | Code review; now covered by `tests/wdt_expire_test.S` (the original line is a mutant in `tests/mutate.py`) |
| Program-counter limit | PC saturated at byte 348, which blocked longer programs | Code review (removed in the infrastructure commit) |

The infrastructure changes (hex loading via plusargs instead of hard-coded Windows paths, memory map, larger memories) are in a separate commit.

## Limitations

* **No synthesis results.** Area, f<sub>max</sub> and power of the DOT4 and Zmmul units are unknown. The speed-ups are in cycles, not seconds.
* **Hand-written assembly kernels.** There is no compiler integration yet.
* **No accumulate form.** `dot4` writes `rd` and needs a separate `add`, because the register file has two read ports.
* **Missing ISA features.** No CSRs, exceptions, `fence` or `ecall`, so the official `riscv-tests`/`riscv-arch-test` suites cannot run unmodified.
* **Self-written golden model.** See [Is the golden model independent?](verification.md#is-the-golden-model-independent).
* **Watchdog interrupt.** `wdt_irq` (CTRL bit 1) is not tested, because the core has no interrupt handling to connect it to.
* **Behavioural memories.** The memories are asynchronous-read arrays and are not FPGA block-RAM friendly as written.
* **Verilator versions.** CI uses Ubuntu's Verilator package (5.020); local testing used 5.052.

## Future work

1. **Synthesis:** Yosys + OpenROAD/LibreLane on the IHP SG13G2 open PDK, to report area and f<sub>max</sub> with and without the extensions, and pipeline the multiplier if it becomes the critical path.
2. **Accumulating `dot4a`:** read `rd` as a third source (third read port, or a dedicated accumulator) to remove the extra `add`.
3. **Compiler path:** emit DOT4 from C with `.insn` / inline assembly, and run a small quantized-inference kernel (e.g. one convolution layer).
4. **Formal checking:** prove `dot4_unit` equivalent to a reference model, and check the forwarding properties with SymbiYosys.
5. **Coprocessor variant:** move DOT4 into a coprocessor behind the CORE-V eXtension Interface (CV-X-IF).
