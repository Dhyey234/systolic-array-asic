# INT8 Systolic Array Accelerator

INT8 Systolic Array Accelerator is a configurable, output-stationary INT8 matrix accelerator in SystemVerilog. The word-mapped ready/valid host interface feeds banked operand memories. A tile scheduler injects signed operands into a processing-element mesh, accumulates into INT32, and writes back results with optional bias, ReLU and signed requantization. An independent Python oracle checks results and protocol behavior. [Architecture](docs/ARCHITECTURE.md) · [Host and numerical contract](docs/SPEC.md)

![INT8 Systolic Array Accelerator architecture showing the host interface, scratchpads, array and postprocessing](assets/architecture.svg)

## Verification quick start

Use Linux or Ubuntu WSL with Python 3.11+, GNU Make, a C++20 compiler and Verilator. There are no Python package dependencies. On Ubuntu 26.04 x86-64, `make setup` installs the checksum-pinned Verilator 5.032 package locally, or use an installed compatible Verilator. To use the exact Verilator toolchain from the archived RTL runs, use `scripts/bootstrap-verification.sh oss` for the checksum-pinned OSS CAD Suite.

```bash
sudo apt-get install python3 make g++ verilator
make test-4 JOBS=2
```

Use `make test-mutations JOBS=2` for the full RTL verification suite. It writes the input to `make benchmarks` under `results/local/`. The full archived run verified 347 matrix operations and 13,116 output words and detected both injected arithmetic faults. The mapped-gate check is a separate 4×4 test with 115 operations and 2,534 output comparisons. [Verification](docs/VERIFICATION.md) · [Raw RTL results](results/verification/regression.json)

## Results

| Matrix shape | 4×4 busy cycles | 8×8 busy cycles | 4×4 MACs/cycle | 8×8 MACs/cycle |
| --- | ---: | ---: | ---: | ---: |
| 4 × 4 × 4 | 15 | 27 | 4.27 | 2.37 |
| 8 × 8 × 8 | 76 | 31 | 6.74 | 16.52 |

Both runs use `MAX_DIM=8`. Busy counters cover clear, feed, drain and writeback. For the 8×8×8 workload, the host window measured 476 and 430 cycles, respectively. Operations per second are clock-scaled projections from RTL counters. [Benchmark methodology](docs/BENCHMARKS.md)

The routed `fab0209` baseline had 23 independent stream markers at 4×4 and four at 8×8. The later `bd82257` 8×8 refinement removed the single library-cell spacing marker. Three independent antenna markers remain and extracted setup/hold slack is +26.209/+30.235 ps at a 5 ns typical-corner target. The separate VCD analysis estimates activity power on the baseline netlists. This is an educational Nangate45 flow at a single modeled corner. [Baseline and local reproduction](docs/PHYSICAL_DESIGN.md) · [Final refinement and activity power](docs/REFINEMENT.md)

The public source tree includes the flow, verification evidence and compact physical summaries. Generate layout streams, mapped netlists, checkpoints and CAD reports locally using the pinned OpenROAD environment. [Result index](results/README.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

INT8 Systolic Array Accelerator was developed with agent assistance. [Source provenance](PROVENANCE.md) · [MIT license](LICENSE) · [Release notes](CHANGELOG.md)
