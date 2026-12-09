# int8 GEMV y = W.x on five kernels; each kernel's cycle count is sent to
# SYS_REPORT, and the number of wrong outputs is the EXIT code.
# Kernel ABI: a0 = W, a1 = x, a2 = y, a3 = rows, a4 = cols.

.text
_start:
    li   sp, 0x1000FFF0
    li   s11, 0xF0000000
    li   s3, 0
    la   s4, kernel_table
    la   s5, Y
    li   s6, NKERNELS
run_next:
    la   a0, W
    la   a1, X
    mv   a2, s5
    li   a3, ROWS
    li   a4, COLS
    lw   t6, 0(s4)
    lw   s0, 8(s11)
    jalr ra, 0(t6)
    lw   s1, 8(s11)
    sub  s1, s1, s0
    sw   s1, 12(s11)
    mv   a0, s5
    la   a1, YREF
    li   a2, ROWS
    call check
    add  s3, s3, a0
    addi s4, s4, 4
    addi s5, s5, ROWS*4
    addi s6, s6, -1
    bnez s6, run_next
    sw   s3, 0(s11)
halt:
    j    halt

# a0 = number of mismatches between a0[0..a2) and a1[0..a2)
check:
    li   t0, 0
check_loop:
    lw   t1, 0(a0)
    lw   t2, 0(a1)
    addi a0, a0, 4
    addi a1, a1, 4
    beq  t1, t2, check_ok
    addi t0, t0, 1
check_ok:
    addi a2, a2, -1
    bnez a2, check_loop
    mv   a0, t0
    ret

# --- 1. RV32I only: shift-and-add multiply (same algorithm as libgcc __mulsi3)
gemv_soft:
    mv   s10, ra
soft_row:
    li   s9, 0
    mv   t1, a1
    mv   t2, a4
soft_col:
    lb   a5, 0(a0)
    lb   a6, 0(t1)
    addi a0, a0, 1
    addi t1, t1, 1
    jal  ra, mulsi3
    add  s9, s9, a7
    addi t2, t2, -1
    bnez t2, soft_col
    sw   s9, 0(a2)
    addi a2, a2, 4
    addi a3, a3, -1
    bnez a3, soft_row
    jr   s10

# a7 = a5 * a6; clobbers a5, a6, t5
mulsi3:
    li   a7, 0
mulsi3_loop:
    andi t5, a6, 1
    beqz t5, mulsi3_skip
    add  a7, a7, a5
mulsi3_skip:
    srli a6, a6, 1
    slli a5, a5, 1
    bnez a6, mulsi3_loop
    ret

# --- 2. Zmmul: one MAC per iteration
gemv_mul:
mul_row:
    li   t0, 0
    mv   t1, a1
    mv   t2, a4
mul_col:
    lb   t3, 0(a0)
    lb   t4, 0(t1)
    addi a0, a0, 1
    addi t1, t1, 1
    mul  t3, t3, t4
    addi t2, t2, -1
    add  t0, t0, t3
    bnez t2, mul_col
    sw   t0, 0(a2)
    addi a2, a2, 4
    addi a3, a3, -1
    bnez a3, mul_row
    ret

# --- 3. Zmmul: four MACs per iteration
gemv_mul_x4:
    srli a4, a4, 2
mul4_row:
    li   t0, 0
    mv   t1, a1
    mv   t2, a4
mul4_col:
    lb   t3, 0(a0)
    lb   t4, 0(t1)
    lb   t5, 1(a0)
    lb   t6, 1(t1)
    lb   a5, 2(a0)
    lb   a6, 2(t1)
    lb   a7, 3(a0)
    lb   s8, 3(t1)
    mul  t3, t3, t4
    mul  t5, t5, t6
    mul  a5, a5, a6
    mul  a7, a7, s8
    addi a0, a0, 4
    addi t1, t1, 4
    add  t0, t0, t3
    add  t0, t0, t5
    add  t0, t0, a5
    add  t0, t0, a7
    addi t2, t2, -1
    bnez t2, mul4_col
    sw   t0, 0(a2)
    addi a2, a2, 4
    addi a3, a3, -1
    bnez a3, mul4_row
    ret

# --- 4. DOT4: four MACs per instruction
gemv_dot4:
    srli a4, a4, 2
dot_row:
    li   t0, 0
    mv   t1, a1
    mv   t2, a4
dot_col:
    lw   t3, 0(a0)
    lw   t4, 0(t1)
    addi a0, a0, 4
    addi t1, t1, 4
    dot4 t3, t3, t4
    addi t2, t2, -1
    add  t0, t0, t3
    bnez t2, dot_col
    sw   t0, 0(a2)
    addi a2, a2, 4
    addi a3, a3, -1
    bnez a3, dot_row
    ret

# --- 5. DOT4: sixteen MACs per iteration
gemv_dot4_x4:
    srli a4, a4, 4
dot4u_row:
    li   t0, 0
    mv   t1, a1
    mv   t2, a4
dot4u_col:
    lw   t3, 0(a0)
    lw   t4, 0(t1)
    lw   t5, 4(a0)
    lw   t6, 4(t1)
    lw   a5, 8(a0)
    lw   a6, 8(t1)
    lw   a7, 12(a0)
    lw   s8, 12(t1)
    dot4 t3, t3, t4
    dot4 t5, t5, t6
    dot4 a5, a5, a6
    dot4 a7, a7, s8
    addi a0, a0, 16
    addi t1, t1, 16
    add  t0, t0, t3
    add  t0, t0, t5
    add  t0, t0, a5
    add  t0, t0, a7
    addi t2, t2, -1
    bnez t2, dot4u_col
    sw   t0, 0(a2)
    addi a2, a2, 4
    addi a3, a3, -1
    bnez a3, dot4u_row
    ret

.data
.align 2
kernel_table:
    .word gemv_soft, gemv_mul, gemv_mul_x4, gemv_dot4, gemv_dot4_x4
