VERILATOR ?= verilator
PYTHON    ?= python3
BUILD     := build
SEEDS     ?= 100

RTL       := $(sort $(wildcard rtl/*.sv))
VFLAGS    := --binary --timing --assert -j 0 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL \
             -Wno-UNUSEDPARAM -Wno-VARHIDDEN -Wno-PINCONNECTEMPTY

# Verilator's generated makefiles cannot live in a path containing spaces.
empty     :=
space     := $(empty) $(empty)
OBJ       ?= $(if $(findstring $(space),$(CURDIR)),$(HOME)/.cache/rv32-dot4,$(CURDIR)/$(BUILD)/obj)

SIM       := $(BUILD)/core/Vtb_top
UNIT      := $(BUILD)/unit/Vtb_dot4_unit
TRACE_SIM := $(BUILD)/trace/Vtb_top
WAVE_PROGS := tests/wdt_test.S tests/wdt_expire_test.S tests/dot4_pipeline.S

.PHONY: all sim test unit isa wdt isa-rv32i random random-rv32i bench waves gtkwave-shots lint clean

all: test

sim: $(SIM)

$(SIM): $(RTL) tb/tb_top.sv $(wildcard tb/core_assertions.sv)
	@mkdir -p $(OBJ)
	$(VERILATOR) $(VFLAGS) --top-module tb_top $^ --Mdir $(OBJ)/core -o Vtb_top > $(BUILD)/verilator_core.log 2>&1 || (cat $(BUILD)/verilator_core.log; false)
	@mkdir -p $(BUILD)/core && cp $(OBJ)/core/Vtb_top $@

# Same testbench with waveform dumping compiled in (+trace=<file.vcd>).
$(TRACE_SIM): $(RTL) tb/tb_top.sv $(wildcard tb/core_assertions.sv)
	@mkdir -p $(OBJ) $(BUILD)
	$(VERILATOR) $(VFLAGS) --trace --trace-structs -DTRACE --top-module tb_top $^ --Mdir $(OBJ)/trace -o Vtb_top > $(BUILD)/verilator_trace.log 2>&1 || (cat $(BUILD)/verilator_trace.log; false)
	@mkdir -p $(BUILD)/trace && cp $(OBJ)/trace/Vtb_top $@

$(UNIT): rtl/dot4_unit.sv tb/tb_dot4_unit.sv
	@mkdir -p $(BUILD)
	@mkdir -p $(OBJ)
	$(VERILATOR) $(VFLAGS) --top-module tb_dot4_unit $^ --Mdir $(OBJ)/unit -o Vtb_dot4_unit > $(BUILD)/verilator_unit.log 2>&1 || (cat $(BUILD)/verilator_unit.log; false)
	@mkdir -p $(BUILD)/unit && cp $(OBJ)/unit/Vtb_dot4_unit $@

$(SIM): | $(BUILD)
$(BUILD):
	mkdir -p $(BUILD)

unit: $(UNIT)
	$(PYTHON) tests/gen_dot4_vectors.py $(BUILD)/dot4_vectors.txt
	$(UNIT) +vectors=$(BUILD)/dot4_vectors.txt

isa: $(SIM)
	$(PYTHON) tools/run.py isa
	$(PYTHON) tools/run.py prog tests/wdt_test.S tests/dot4_pipeline.S

wdt: $(SIM)
	$(PYTHON) tools/run.py rtl tests/wdt_expire_test.S --plusarg +expect_wdt_reset

isa-rv32i: $(SIM)
	$(PYTHON) tools/run.py isa --no-ext

random: $(SIM)
	$(PYTHON) tools/run.py random --seeds $(SEEDS)

random-rv32i: $(SIM)
	$(PYTHON) tools/run.py random --seeds $(SEEDS) --no-ext

bench: $(SIM)
	$(PYTHON) tools/run.py bench

test: unit isa wdt random bench

# VCD waveforms for GTKWave (build/waves/*.vcd) and SVG snapshots (docs/waves/*.svg)
waves: $(TRACE_SIM)
	$(PYTHON) tools/run.py rtl --sim $(TRACE_SIM) --trace $(BUILD)/waves --plusarg +expect_wdt_reset tests/wdt_expire_test.S
	$(PYTHON) tools/run.py rtl --sim $(TRACE_SIM) --trace $(BUILD)/waves tests/wdt_test.S tests/dot4_pipeline.S
	$(PYTHON) tools/wave2svg.py --outdir docs/waves $(BUILD)/waves

# Screenshots of the same dumps taken in GTKWave itself (docs/waves/gtkwave/*.png).
# Run after `make waves`; opens a GTKWave window briefly for each dump.
GTKWAVE ?= gtkwave
gtkwave-shots:
	@mkdir -p docs/waves/gtkwave
	@for n in wdt_expire_test wdt_test dot4_pipeline; do \
	  GRAB_OUT=docs/waves/gtkwave/$$n.png GDK_BACKEND=x11 \
	    $(GTKWAVE) -S tools/gtkwave_grab.tcl $(BUILD)/waves/$$n.vcd waves/$$n.gtkw 2>/dev/null | grep '^SIG' ; \
	done

lint:
	$(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL --top-module pipelinetop $(RTL)

clean:
	rm -rf $(BUILD) $(OBJ)
