# Bounded DRC and activity-power refinement

The completed physical-design baseline is engineering archive commit `fab0209`. The final refinement is `bd82257`. The refinement used separate outputs under `build/refinement/`. The baseline results and trace-based power keep their own provenance. [Baseline physical design](PHYSICAL_DESIGN.md)

## Stream markers and repair options

| Baseline configuration | Independent KLayout findings | Diagnosis |
| --- | --- | --- |
| 4×4 | 23 antenna markers | DEF segment matches associate the markers with clock, reset, and five host request nets. A connected net can contribute multiple marker polygons. |
| 8×8 | Three antenna markers and one `METAL1.5` spacing marker | DEF segment matches identify the three antenna sites on host request nets. The spacing edge pair is inside the library cell `OAI221_X4`. |

OpenROAD's antenna checker reported zero violations on both baseline databases. The pinned technology LEF has no antenna-ratio limits and the cell LEF has no `CORE ANTENNACELL` master. The independent stream deck uses a 300:1 metal-to-gate area ratio for the flagged layers. This difference in rule inputs explains why zero OpenROAD antenna findings leave independent markers open. Layer jumps and buffering closer to the ports are possible design changes, but their effects would have to be checked against the stream deck and extracted timing. A one-iteration jumper-only probe on each baseline final OpenDB returned zero repairs, with zero native antenna findings before and after. The 23 independent 4×4 markers and all three 8×8 antenna markers remain open. The routed experiment changes a single cell to separate the library spacing question from port rebuffering.

The same FreePDK45 deck reports zero items on isolated `OAI221_X1` and `OAI221_X2`, and reproduces one `METAL1.5` item on isolated `OAI221_X4`. The routed candidate substitutes `X2` for the sole `X4` instance, `_184538_`, in a copy of the 8×8 global-route database. The cells have matching logical ports and different footprints, so the candidate uses detailed routing to connect the replacement's actual pins. The experiment caps detailed routing at 12 iterations and runs with two CPUs and two OpenROAD workers.

## Routed 8×8 result

| Check, Nangate45 typical at 5 ns | Baseline | `OAI221_X2` refinement |
| --- | ---: | ---: |
| Detailed-route markers | 0 | 0 |
| Independent antenna markers | 3 | 3 |
| Independent `METAL1.5` markers | 1 | 0 |
| Extracted setup worst slack (ps) | +26.287 | +26.209 |
| Extracted hold worst slack (ps) | +30.165 | +30.235 |
| Routed standard-cell area (µm²) | 188,910 | 188,909 |
| Routed signal wirelength (µm) | 1,681,531 | 1,681,448 |

The candidate completed all checks. The cell-master comparison found exactly one replacement. Kepler Formal reported the final candidate logically identical to the reference synthesis netlist. OpenRCX extraction and OpenSTA report zero setup and hold failing endpoints. The setup margin fell by 0.078 ps. KLayout validated the GDSII hierarchy and reported the remaining three antenna items on the same layer categories as the baseline. The release includes the measured checks and identities of the archived inputs and outputs. Generate a stream or marker database locally with the commands below. [Candidate summary](../results/physical/refinement/8x8-oai221-x2/summary.json)

## Activity-derived power

| Baseline array | Trace window | VCD-annotated pins | Total OpenSTA power estimate |
| --- | --- | ---: | ---: |
| 4×4 | Raw, 2,462.5 ns | 178,363 of 178,887 (99.71%) | 11.451 mW |
| 4×4 | Fused, 2,542.5 ns | 178,363 of 178,887 (99.71%) | 11.934 mW |
| 8×8 | Raw, 2,232.5 ns | 372,939 of 373,751 (99.78%) | 18.846 mW |
| 8×8 | Fused, 2,312.5 ns | 372,939 of 373,751 (99.78%) | 19.314 mW |

The final baseline netlists matched all 64 oracle results per trace, and OpenSTA emitted no `STA-2402` warning in any of the four activity runs. The baseline vectorless totals of 12.111 mW and 20.409 mW carry that warning. Direct pin annotation gives these samples a stronger basis for estimating switching activity. The estimates remain specific to the traced host transaction and use a typical-corner, zero-delay gate simulation. Unannotated pins still depend on OpenSTA's activity model, and the trace omits delay-induced glitches and workload variation. [4×4 activity evidence](../results/physical/refinement/activity/4x4/activity.json) · [8×8 activity evidence](../results/physical/refinement/activity/8x8/activity.json)

## Reproduction

First set up the pinned ORFS environment. Generate the baseline 8×8 global-route checkpoint with `physical_design/run.sh 8 grt`, then generate the baseline stream and deck with `physical_design/run.sh 8 finish` and `physical_design/run.sh 8 drc`. If the guarded replacement cannot find the archived instance and master, inspect the reconstructed netlist and global-route database before applying the ECO. Build intermediates and full waveform files belong under `build/refinement/`. The routed candidate starts with copies of `5_1_grt.odb`, `5_1_grt.sdc`, and `1_synth_lec.v` from the baseline 8×8 result directory. The Make old-file options keep the original global-route checkpoint and equivalence reference independent of the upstream synthesis and placement graph.

```bash
v=nangate45/accelerator_8x8/base
baseline="build/physical/results/$v"
candidate="build/refinement/eco8-replay"
mkdir -p "$candidate/results/$v"
cp -p "$baseline"/{5_1_grt.odb,5_1_grt.sdc,1_synth_lec.v} "$candidate/results/$v/"
work="/work/$candidate"
options=(-j1 -o "$work/results/$v/5_1_grt.odb" -o "$work/results/$v/1_synth_lec.v"
         DESIGN_CONFIG=/work/physical_design/config.mk WORK_HOME="$work"
         ARRAY_SIZE=8 NUM_CORES=2 DETAILED_ROUTE_END_ITERATION=12
         PRE_DETAIL_ROUTE_TCL=/work/physical_design/refinement/oai221_x2.tcl
         KLAYOUT_DRC_FILE=/work/build/physical/decks/FreePDK45_drc_2worker.py)
cpus=$(python3 -c 'import os; print(",".join(map(str, sorted(os.sched_getaffinity(0))[:2])))')
timeout -k 5s 53m taskset -c "$cpus" physical_design/exec-orfs.sh make "${options[@]}" route finish drc
physical_design/exec-orfs.sh python3 /work/physical_design/check_gds.py "$work/results/$v/6_final.gds"
```

The stream-deck copy with its thread count set to two is generated by the baseline DRC wrapper. If it is missing, use `PD_RESUME_GRT=1 PD_THREADS=2 physical_design/run.sh 8 drc` to prepare the copy and run the baseline stream check.

For the activity experiment, complete `physical_design/run.sh 4 finish` and `physical_design/run.sh 8 finish` against the baseline configuration. Run `taskset -c "$cpus" python3 -m physical_design.activity_power 4` and the same command with `8`, sequentially. Verilator traces the actual baseline final logical netlists using Nangate45 Liberty-derived, zero-delay gate models. The existing software oracle checks all 64 result words for each trace. Both samples run the same deterministic 8×8×8 matrix pair. The raw sample returns INT32 and the fused sample uses bias, ReLU, and signed requantization. The trace includes reset, input preload, compute, and output readback. The harness timestamps are rescaled to the 5 ns constraint before OpenSTA reads the trace. The power analysis uses the final OpenDB, extracted SPEF, matching Liberty models, and the measured activity window.

To reproduce the native jumper probe, set `PD_DATABASE` to the container path of the baseline final OpenDB file and run the pinned OpenROAD executable with `physical_design/refinement/probe_antenna.tcl`. The probe checks both sides of one repair attempt in memory and writes its findings to stdout.
