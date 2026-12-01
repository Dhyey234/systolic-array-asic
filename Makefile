PYTHON ?= python3
JOBS ?= 2
PD_ARRAY ?= 4
REPORT_DIR ?= results/local
REGRESSION := $(REPORT_DIR)/verification/regression.json
PHYSICAL_METRICS ?= $(or $(wildcard $(REPORT_DIR)/physical/metrics.json),results/physical/metrics.json)

.PHONY: help setup test test-4 test-mutations software-test gate-test benchmarks workload diagrams
.PHONY: setup-pd synth physical physical-metrics

help:
	@printf '%s\n' \
	  'make setup            Install Verilator locally from the Ubuntu package' \
	  'make test-4           Run software tests and the 4x4 RTL regression' \
	  'make test             Run software tests and the complete RTL regression' \
	  'make test-mutations   Run the complete regression and injected faults' \
	  'make gate-test        Check the mapped 4x4 netlist with the host regression' \
	  'make benchmarks       Analyze the local regression and render charts' \
	  'make workload         Run the fixed-point and float software workload' \
	  'make diagrams         Regenerate the design diagrams' \
	  'make setup-pd         Install the pinned rootless OpenROAD environment' \
	  'make synth            Synthesize the default ASIC configuration' \
	  'make physical         Route the default ASIC configuration and export GDS' \
	  'make physical-metrics Extract local physical-design statistics'

setup:
	scripts/bootstrap-verification.sh ubuntu

setup-pd:
	physical_design/bootstrap.sh rootless

software-test:
	$(PYTHON) -m unittest software.test_software

test: software-test
	$(PYTHON) -m verification.run --jobs $(JOBS) --report "$(REGRESSION)"

test-4: software-test
	$(PYTHON) -m verification.run --array 4 --max-dim 8 --jobs $(JOBS)  \
	  --report "$(REPORT_DIR)/verification/4x4.json"

test-mutations: software-test
	$(PYTHON) -m verification.run --jobs $(JOBS) --mutation --report "$(REGRESSION)"

gate-test:
	$(PYTHON) -m verification.gate --report "$(REPORT_DIR)/verification/gate-4x4.json"

benchmarks:
	$(PYTHON) -m benchmarks.measure --regression "$(REGRESSION)"  \
	  --physical "$(PHYSICAL_METRICS)" --output "$(REPORT_DIR)/benchmarks.json"  \
	  --charts "$(REPORT_DIR)/assets"

workload:
	$(PYTHON) -m software.workload

diagrams:
	$(PYTHON) scripts/render_architecture.py
	cp assets/architecture.svg portfolio/architecture.svg

synth:
	PD_THREADS="$(JOBS)" physical_design/run.sh "$(PD_ARRAY)" synth

physical:
	PD_THREADS="$(JOBS)" physical_design/run.sh "$(PD_ARRAY)" finish

physical-metrics:
	$(PYTHON) physical_design/collect.py --output "$(REPORT_DIR)/physical"
