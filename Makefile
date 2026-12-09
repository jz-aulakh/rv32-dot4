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
OBJ       ?= $(if $(findstring $(space),$(CURDIR)),$(HOME)/.cache/rv32-dot4,$(CURDIR)/$(BUILD))

SIM       := $(BUILD)/core/Vtb_top
UNIT      := $(BUILD)/unit/Vtb_dot4_unit

.PHONY: all sim test unit isa isa-rv32i random random-rv32i bench lint clean

all: test

sim: $(SIM)

$(SIM): $(RTL) tb/tb_top.sv $(wildcard tb/core_assertions.sv)
	@mkdir -p $(OBJ)
	$(VERILATOR) $(VFLAGS) --top-module tb_top $^ --Mdir $(OBJ)/core -o Vtb_top > $(BUILD)/verilator_core.log 2>&1 || (cat $(BUILD)/verilator_core.log; false)
	@mkdir -p $(BUILD)/core && cp $(OBJ)/core/Vtb_top $@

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
	$(PYTHON) tools/run.py prog tests/wdt_test.S

isa-rv32i: $(SIM)
	$(PYTHON) tools/run.py isa --no-ext

random: $(SIM)
	$(PYTHON) tools/run.py random --seeds $(SEEDS)

random-rv32i: $(SIM)
	$(PYTHON) tools/run.py random --seeds $(SEEDS) --no-ext

bench: $(SIM)
	$(PYTHON) tools/run.py bench

test: unit isa random bench

lint:
	$(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL --top-module pipelinetop $(RTL)

clean:
	rm -rf $(BUILD) $(OBJ)
