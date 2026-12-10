# Watchdog: if software stops feeding, the watchdog must expire and reset the core.
#
# First boot: write a marker to data memory (which the reset does not clear),
# arm the watchdog with a short timeout, then spin without feeding.
# After the watchdog reset the core restarts at PC 0, finds the marker and checks
# that the watchdog registers are back at their reset values.
#
# Exit codes: 0 pass, 1 watchdog never fired, 2 WDT registers not reset.
# RTL only (the golden ISS does not model the watchdog); run with +expect_wdt_reset.
.data
marker: .word 0
.text
_start:
    la   s2, marker
    lw   t0, 0(s2)
    li   t1, 0x5A5A
    beq  t0, t1, after_reset
    sw   t1, 0(s2)          # remember that we have booted once
    li   s0, 0x40000000
    li   t0, 40
    sw   t0, 4(s0)          # TIMEOUT = 40 cycles
    sw   x0, 8(s0)          # FEED: load the counter
    li   t0, 1
    sw   t0, 0(s0)          # enable, no IRQ
    li   s1, 1000
hang:                       # "stuck" software: never feeds the watchdog
    addi s1, s1, -1
    bnez s1, hang
    li   a0, 1
    j    done
after_reset:
    li   s0, 0x40000000
    li   a0, 2
    lw   t0, 0(s0)          # CTRL must be 0 (disabled)
    bnez t0, done
    lw   t0, 4(s0)          # TIMEOUT must be 0
    bnez t0, done
    li   a0, 0
done:
    li   t0, 0xF0000000
    sw   a0, 0(t0)
halt:
    j    halt
