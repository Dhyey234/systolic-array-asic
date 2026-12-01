export PLATFORM = nangate45
export DESIGN_NAME = accelerator
export DESIGN_NICKNAME = accelerator_$(ARRAY_SIZE)x$(ARRAY_SIZE)

ARRAY_SIZE ?= 4
export VERILOG_FILES = $(sort $(wildcard /work/rtl/*.sv))
export VERILOG_TOP_PARAMS = ARRAY_SIZE $(ARRAY_SIZE) MAX_DIM 8
export SDC_FILE = /work/physical_design/constraints.sdc
export SYNTH_HDL_FRONTEND = slang
export SYNTH_REPEATABLE_BUILD = 1

export CORE_UTILIZATION = 40
export CORE_MARGIN = 5
export PLACE_DENSITY_LB_ADDON = 0.15
export TNS_END_PERCENT = 100
