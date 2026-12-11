# rv32-dot4: Usage

[← back to README](../README.md)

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
docs/                   design / verification / benchmark / usage docs, block diagram
docs/waves/             waveform snapshots (SVG); gtkwave/ holds GTKWave screenshots (PNG)
bench/
  gemv.S                  five GEMV kernels + driver
  gen_gemv_data.py        random operands + reference result
.github/workflows/ci.yml  CI: make test + mutation check
```

## Tools

**`rvasm.py`** is a two-pass assembler that outputs `<prefix>.imem.hex` and `<prefix>.dmem.hex`.

* **Instructions:** all of RV32I except `fence`/`ecall`/`ebreak`/CSRs, plus Zmmul and `dot4`.
* **Pseudo-instructions:** `li la mv not neg nop j jr ret call beqz bnez bgt ble bgtu bleu`.
* **Directives:** `.text .data .word .half .byte .space .align .equ`.
* **Expressions:** labels and `.equ` names with `+ - * << >>`.

**`iss.py`** executes the same hex images with the same memory map. It counts retired instructions and writes register/memory dumps in the testbench's format, so `run.py` can diff them line by line. Reads of `CYCLE` return the retired-instruction count, which is how the benchmark gets instruction counts.
