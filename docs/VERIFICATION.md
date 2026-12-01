# Verification

Run `make test` from the repository root after installing Verilator and a C++ toolchain. The regression builds three accelerator configurations in order, starting with the 4×4 baseline. `make test JOBS=1` reduces concurrent compiler memory use. The full fault-injection run and a targeted baseline run are also available.

```sh
python3 -m verification.run --mutation --jobs 2 --report results/local/verification/regression.json
python3 -m verification.run --array 4 --max-dim 8 --seed 1618033 --report results/local/verification/baseline.json
```

The driver selects the repository-local OSS CAD Suite if installed and otherwise uses a local Debian package extraction or a Verilator executable on `PATH`. Set `VERILATOR` to select a specific executable. The checked-in [regression report](../results/verification/regression.json) records the tool version, RTL source hash, seed, and per-configuration results. Verilator's compiled models, logs, raw code-coverage data and small VCD traces are under `build/verification/`. The regression exits with a nonzero status on compilation or test failures and writes a JSON failure record.

## Test architecture

[The Python oracle](../software/reference.py) expresses arithmetic independently of the RTL scheduler. Its direct dot-product loops apply signed INT32 wrap and then apply bias, ReLU and requantization. The Python generator writes expected results and directed or seeded-random stimuli to plain text files. The C++ testbench exercises the external ready/valid port and compares every returned output word to those files.

| Target | Method and checks |
| --- | --- |
| Processing element | Seeded valid combinations, signed operands, link forwarding, step hold, clear, reset and INT32 wrap. A run of 131,072 products of −128 × −128 crosses from +2,147,467,264 to −2,147,483,648. |
| Systolic array | Check every accumulator after every step across four values of K using the arrival relation `k = cycle - row - column`. Insert a paused step and drive invalid lanes with nonzero data during drain. Check final sums against the direct dot product. |
| Postprocess | Compare 2,048 oracle vectors covering INT32 extrema, signed multipliers, all flag combinations, a 0–31 shift range, bias wrap, sign extension, ReLU and saturation. Directed integration cases check both signs of ties-away rounding. |
| Integrated accelerator | Load matrices and biases through the memory map. Check edge and full tiles, memory bounds, illegal commands, all seven counter values, status transitions, consecutive jobs, response stability under randomized stalls, a simultaneous request/response handshake, and synchronous reset during compute with an unconsumed response. |
| Neural-network workload | Load the two quantized dense layers through the same RTL interface. Read actual hidden-layer results from the RTL and use them as the second layer's INT8 inputs. Check every hidden value and logit and record the predicted classes. |

## Recorded results

The pinned Verilator run used seed `1618033` and checked 96 random jobs per configuration.

| Array | Maximum dimension | Complete jobs | Compared output words | RTL line points hit |
| --- | ---: | ---: | ---: | ---: |
| 4×4 | 8 | 115 | 2,534 | 106 of 107 |
| 8×8 | 8 | 115 | 2,670 | 104 of 107 |
| 8×8 | 16 | 117 | 7,912 | 106 of 107 |

The state recovery case remained unexercised in all three configurations. The two next-tile cases require a job larger than the array and were exercised in the 4×4 and 8×8 / 16 configurations. The neural-network fixture classified all eight samples correctly on each configuration.

A supplemental [MAX_DIM=32 run](../results/verification/max-dim-32.json) passed 29 jobs and 4,065 output comparisons on 8×8, including a full 32×32×32 job that exercises the top address of the operand and result windows.

The resume validation reused the existing Verilator binaries, regenerated test vectors from the current Python oracle and checked the archived RTL fingerprint. All three runs reproduced their per-job counters, protocol results, classifier predictions and output comparison counts. The mapped 4×4 replay also reproduced its 115 jobs and 2,534 comparisons, and its netlist SHA-256 matched the archived synthesis artifact. The same replay reproduced the supplemental MAX_DIM=16 and 32 results and both deliberate fault failures. The [regression](../results/verification/regression.json) preserves the original coverage evidence.

## Assertions and coverage

[Bound SystemVerilog assertions](../verification/interface_assertions.sv) check source and sink stability during stalls, request exclusion when the response slot is full, the one-cycle response contract, and the absence of unsolicited responses. The simulator also records cover points for a stalled response and a simultaneous response/request swap. The JSON functional coverage reports dimensions, row and column tile counts, edge combinations, mode flags, exercised requantization shifts, multiplier signs, and observed response stalls by configuration.

Code coverage is written as `coverage.dat` next to each integrated model. The harness also passed the full three-configuration and mutation suite with the pinned Ubuntu Verilator 5.032 package. Generate annotated sources from a local run using Verilator's bundled utility.

```sh
.tools/oss-cad-suite/bin/verilator_coverage --annotate build/verification/coverage-a4-d8 build/verification/a4-d8/coverage.dat
```

Line coverage counts simulator instrumentation points with at least one hit in the integrated run. Verilator simulates this design with two-state logic.

## Mapped gate regression

`make gate-test` uses the pinned physical environment to derive functional Verilog models from Nangate45 Liberty. It substitutes the actual mapped 4×4 netlist into the same Verilator host harness. The [gate report](../results/verification/gate-4x4.json) records 115 complete operations and 2,534 checked output words, including the chained classifier and protocol cases. Run `make synth` first to generate the mapped netlist locally. The public tree preserves the archived comparison counts and hash. Gate simulation uses zero-delay models. Four-state X propagation, proof of RTL-to-netlist equivalence, and SDF-annotated simulations remain open.

## Physical implementation equivalence

The pinned ORFS final stage compares the synthesized logical netlist with the final logical netlist after physical optimization, using Nangate45 Liberty models in Kepler Formal. The archived 4×4 and 8×8 baseline logs report identical circuits. The [baseline metrics](../results/physical/metrics.json) preserve the status for each configuration. The 4×4 RTL oracle comparison and mapped gate regression establish the functional baseline. [Physical stage results](PHYSICAL_DESIGN.md#recorded-stage-status)

The first 4×4 Kepler run used its default helper concurrency. A repeat under a two-CPU cap gave the same result. The recovery validation replayed both matching `MAX_DIM=8` configurations with freshly generated oracle vectors. The 230 jobs matched 5,204 output words with the same RTL digest and protocol results. [Physical recovery RTL replay](../results/verification/physical-resume-rtl.json)

## Mutation testing

The `--mutation` option compiles separate temporary copies of two RTL source files under `build/verification/mutations/`. An unsigned MAC operand changes signed products and a truncated requantization path drops ties-away rounding. Each injected fault must compile and produce an output mismatch against the Python oracle. Both faults triggered numerical mismatches. The unsigned MAC returned `32512` for a value of `-32512`. The requantization mutation returned `1` for a positive tie that should round to `2`. A build failure, assertion failure, timeout or surviving mutant fails the mutation suite.

## Waveform

The [4×4 waveform](../assets/waveform.svg) renders a short Verilator trace around a single 4×4×4 job. The [compressed VCD](../results/verification/waveform.vcd.gz) preserves the run for inspection in a waveform viewer. Regenerate the figure from the local VCD after running the regression.

```sh
python3 -m verification.waveform build/verification/a4-d8/waveform.vcd assets/waveform.svg
```
