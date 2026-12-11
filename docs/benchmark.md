# rv32-dot4: Benchmark

[← back to README](../README.md)

**Workload:** `y = W·x` with int8 `W` (rows × cols) and `x`, and int32 `y`. Five hand-written kernels run back to back on the same data ([`bench/gemv.S`](../bench/gemv.S)):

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
* **Not measured:** the area and clock-frequency cost of four multipliers in EX. A higher cycles-per-second budget could change the wall-clock picture. See [Future work](design.md#future-work).
