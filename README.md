# rv32-dot4: a custom int8 dot-product instruction for a 5-stage RISC-V core

[![ci](https://github.com/jz-aulakh/rv32-dot4/actions/workflows/ci.yml/badge.svg)](https://github.com/jz-aulakh/rv32-dot4/actions/workflows/ci.yml)

`rv32-dot4` extends an existing 5-stage pipelined RV32I core (from a university course project, see [Credits](#credits)) with

* **Zmmul**: `mul`, `mulh`, `mulhsu`, `mulhu`
* **`dot4`**: a custom instruction (custom-0 opcode) that computes a 4-lane signed int8 dot product in one cycle

It is verified in Verilator against a Python golden model and benchmarked on int8 GEMV, the inner loop of quantized neural-network inference.

| Result | Value |
|---|---|
| GEMV speed-up, `dot4` vs. best Zmmul kernel (16×64, unrolled) | **3.77×** fewer cycles (3.88× at 32×128) |
| Cycles per MAC | 5.62 → **1.49** |
| Random differential tests (RTL vs. golden ISS) | 1,100+ programs, 0 mismatches |
| DOT4 unit checks | 22,003 vectors + 262,144 exhaustive lane checks |
| Injected bugs detected by the test suite | 8 / 8 |
| Bugs found and fixed in the original core | 4 |

All numbers come from cycle-accurate RTL simulation. There are no synthesis results yet.

## Architecture

![rv32-dot4 block diagram](docs/architecture.svg)

**Orange:** new in this project. **Yellow:** base block modified or fixed. **Grey:** unchanged. The new units reuse the existing forwarding paths, so the hazard logic needed no changes. See [docs/design.md](docs/design.md) for details.

## Quick start

Requirements: Verilator 5.x, Python ≥ 3.8, GNU make, a C++ compiler. GTKWave is optional. No RISC-V GCC is needed.

```sh
make test     # unit, directed ISA, watchdog, random and benchmark (~25 s)
make bench    # GEMV benchmark table
make waves    # VCD dumps for GTKWave
gtkwave build/waves/dot4_pipeline.vcd waves/dot4_pipeline.gtkw
```

## Documentation

| Doc | Contents |
|---|---|
| [docs/design.md](docs/design.md) | Motivation, DOT4 encoding and semantics, microarchitecture, memory map, base-core bugs, limitations, future work |
| [docs/verification.md](docs/verification.md) | Test layers, coverage, mutation results, waveforms, GTKWave checks |
| [docs/benchmark.md](docs/benchmark.md) | GEMV kernels, method, results, interpretation |
| [docs/usage.md](docs/usage.md) | All commands, running your own program, repository layout, assembler and ISS |

## Credits

* **Base 5-stage RV32I core and watchdog peripheral:** from the EE-321 course project *Design and Verification of a Watchdog Timer Extension for RV32I Processor* by Ibraheem Hasnain, Aneeq ur Rehman and Agha Mushaf Raza ([repository](https://github.com/MushafRaza/Watchdog-Timer-Extension-for-RV32I-Processor)). The first commit holds their files unmodified.
* **Added in this repository:** the Zmmul and DOT4 extensions, the Verilator flow, assembler, golden ISS, all tests and assertions, the mutation check, the benchmark, and the base-core fixes. Author: Muhammad Jahan Zaib.

## License

[MIT](LICENSE) for the work added in this repository. The base-core files remain the work of their original authors.
