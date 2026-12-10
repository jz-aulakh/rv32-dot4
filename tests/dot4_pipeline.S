# Short DOT4 program for the pipeline waveform: load-use stall into DOT4,
# DOT4 -> DOT4 forwarding from MEM and WB, and a Zmmul MUL. Checked against the ISS.
.data
a:  .word 0x01020304
b:  .word 0x01010101
c:  .word 0x80FF7F02
.text
_start:
    la   s0, a
    lw   t0, 0(s0)          # t0 = 0x01020304
    lw   t1, 4(s0)          # t1 = 0x01010101
    dot4 t2, t0, t1         # load-use stall, then forward from WB: 1+2+3+4 = 10
    dot4 t3, t2, t1         # forward from MEM: t2 = 10 -> lanes (10,0,0,0) . (1,1,1,1) = 10
    lw   t4, 8(s0)          # t4 = 0x80FF7F02
    dot4 t5, t4, t4         # (-128)^2 + (-1)^2 + 127^2 + 2^2 = 32518
    add  t6, t5, t3         # 32528
    mul  a1, t6, t2         # 325280
    sw   a1, 12(s0)
    li   a0, 0
    li   t0, 325280
    beq  a1, t0, ok
    li   a0, 1
ok:
    li   t0, 0xF0000000
    sw   a0, 0(t0)
halt:
    j    halt
