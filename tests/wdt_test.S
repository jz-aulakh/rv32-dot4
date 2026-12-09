# Watchdog: feeding faster than the timeout must never trigger a reset.
.text
_start:
    li   s0, 0x40000000
    li   t0, 60
    sw   t0, 4(s0)          # TIMEOUT = 60 cycles
    sw   x0, 8(s0)          # FEED
    li   t0, 1
    sw   t0, 0(s0)          # enable
    li   s1, 30
feed_loop:
    sw   x0, 8(s0)
    li   t1, 5
delay:
    addi t1, t1, -1
    bnez t1, delay
    addi s1, s1, -1
    bnez s1, feed_loop
    sw   x0, 0(s0)          # disable
    li   t0, 0xF0000000
    sw   x0, 0(t0)
halt:
    j    halt
