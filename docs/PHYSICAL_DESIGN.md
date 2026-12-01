# Nangate45 physical design

INT8 Systolic Array Accelerator is an educational block implemented with the Nangate Open Cell Library and FreePDK45 in OpenROAD Flow Scripts (ORFS). Its 4×4 and 8×8 arrays were routed with `MAX_DIM=8`, a 5 ns clock target and Nangate45 typical conditions at 1.10 V and 25 °C. The upstream library describes the platform as nonmanufacturable. [Pinned platform](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/58710a4b342a6f8b3e4b1a87b51def0e2121bcc6/flow/platforms/nangate45) · [Redistribution scope](../THIRD_PARTY_NOTICES.md)

## Recorded stage status

| Archive revision and array | Route markers | Independent stream markers | Extracted setup / hold slack | Routed standard-cell area |
| --- | ---: | --- | ---: | ---: |
| `fab0209` baseline 4×4 | 0 | 23 antenna | +184.211 / +16.783 ps | 92,791 µm² |
| `fab0209` baseline 8×8 | 0 | 3 antenna and 1 spacing | +26.287 / +30.165 ps | 188,910 µm² |
| `bd82257` final 8×8 refinement | 0 | 3 antenna | +26.209 / +30.235 ps | 188,909 µm² |

Both baseline layouts reached final detailed routing, extracted STA, stream hierarchy validation and the independent KLayout check. The worst setup paths originate at the writeback row selector and end in result-bank flops after the row mux and column epilogue. The final 8×8 refinement reroutes a single library-cell master change from `OAI221_X4` to `OAI221_X2`. It clears the library-cell spacing marker and carries archived synthesis-to-final equivalence. The independent stream antenna findings remain open. Router DRC, stream DRC, STA and physical signoff measure different outcomes. [Baseline metrics](../results/physical/metrics.json) · [Refinement and power](REFINEMENT.md)

The baseline vectorless runs emitted an activity-convergence diagnostic. The subsequent 5 ns, zero-delay gate VCD estimates use separate traces of the baseline 4×4 and 8×8 netlists, as documented in the [activity analysis](REFINEMENT.md#activity-derived-power). These estimates describe a deterministic workload in a single corner.

## Reproduce locally

On Linux x86-64 with user and mount namespaces, the rootless setup uses `skopeo` and `umoci` and keeps tools under `.tools/`. Reserve several gigabytes for the pinned image and build outputs. Docker is also supported through `physical_design/bootstrap.sh docker` and `export PD_RUNTIME=docker`. Set `PD_THREADS=1` or `2` to configure the wrapper's tool and CPU limit.

```bash
make setup-pd
physical_design/run.sh 4 synth
make gate-test
physical_design/run.sh 4 finish
physical_design/run.sh 4 drc
physical_design/run.sh 8 finish
physical_design/run.sh 8 drc
make physical-metrics
```

The flow has separate `floorplan`, `place`, `cts`, `grt` and `route` targets. Use `PD_RESUME_GRT=1` with `route`, `finish` or `drc` only when matching global-route ODB and SDC files already exist. See [the refinement replay](REFINEMENT.md#reproduction) for the separate ECO output path and inputs. The wrapper copies and configures the KLayout deck locally when running the stream DRC.

## Pinned tool versions

The Linux/amd64 image digest and ORFS revision are recorded in [toolchain.env](../physical_design/toolchain.env). Inside that image, Yosys reports `0.68+post`, KLayout's Python module reports `0.30.13`, and Kepler Formal reports `1.0.0` with Naja `0.7.34` (`56ddbd31`). The bundled OpenROAD binary reports its version as `unknown`. The image digest identifies the build used for OpenROAD, OpenSTA, and OpenRCX. The platform loads `NangateOpenCellLibrary.tech.lef`, `NangateOpenCellLibrary_typical.lib`, and `rcx_patterns.rules`.

## Physical configuration

| Setting | Value |
| --- | --- |
| Top module | `accelerator` |
| Parameters | `ARRAY_SIZE=4` or `8`, `MAX_DIM=8` for both |
| Library and corner | Nangate45 typical, 1.10 V, 25 °C |
| Clock | 5.000 ns period, 0.100 ns setup uncertainty, 0.050 ns hold uncertainty |
| Input model | 0.500 ns maximum and 0.150 ns minimum delay, `BUF_X1` drive |
| Output model | 0.500 ns maximum and 0.000 ns minimum delay, 4 fF pin load |
| Floorplan | Square, 40% requested core utilization, 5 µm core margin |
| Power distribution | Nangate45 metal1, metal4 and metal7 grid |
| Signal routing layers | metal2 through metal10, clock routing starts at metal4 |

The clock covers the array, controller, host register interface and postprocessing. The active-low reset is synchronous and timed as an input. The constraints are in [constraints.sdc](../physical_design/constraints.sdc). The host delay and load model describes a synchronous block boundary with assumed external timing. The design maps its register banks into standard cells. It uses neither compiled SRAM nor I/O pads.

Yosys reads the SystemVerilog with Slang, lowers the design to RTLIL and maps with ABC. OpenROAD links the mapped Verilog with Nangate45 LEF and Liberty. The flow builds rows, places pins, constructs the power grid and places standard cells. Clock tree synthesis and timing repair precede global and detailed routing. OpenRCX extracts routed parasitics for the final STA report. KLayout merges the routed DEF and standard-cell geometries into GDSII. [ORFS walkthrough](https://openroad-flow-scripts.readthedocs.io/en/latest/tutorials/FlowTutorial.html)

The pinned flow uses Kepler Formal to check the before/after netlists around CTS timing repair. The synthesis-to-RTL cross-check in this repository uses functional mapped gate simulation. [Verification report](VERIFICATION.md)

## Inspect local outputs

The release carries compact summaries and hash identities. The tool-generated layout streams, OpenDB checkpoints, mapped netlists, marker databases, raw CAD reports and physical layout renders are generated locally under `build/` and `results/local/`.

| Output | Location below `build/physical/` |
| --- | --- |
| Technology-mapped 4×4 netlist | `results/nangate45/accelerator_4x4/base/1_2_yosys.v` |
| Global-route checkpoint and constraints | `results/nangate45/accelerator_4x4/base/5_1_grt.{odb,sdc}` |
| Final checkpoint and stream | `results/nangate45/accelerator_4x4/base/6_final.{odb,def,spef,gds}` |
| Final timing and power report | `reports/nangate45/accelerator_4x4/base/6_finish.rpt` |
| Tool metrics | `logs/nangate45/accelerator_4x4/base/*.json` |

Substitute `accelerator_8x8` for the 8×8 run. Use `physical_design/render.sh 4` to render the local checkpoints and `physical_design/block-area.sh` to run the standalone PE and postprocessor synthesis experiment. The collector can create local gzip archives when called with `--archive 4` or `--archive 8`. [OpenSTA documentation](https://github.com/The-OpenROAD-Project/OpenSTA)
