# INT8 Systolic Array Accelerator portfolio package

INT8 Systolic Array Accelerator is an agent-assisted SystemVerilog accelerator for signed INT8 matrix multiplication. Its output-stationary systolic array uses banked operand memory, PE-local INT32 accumulation, tiled scheduling and a fused bias, ReLU and requantization epilogue. The repository contains the independent Python oracle, hardware verification and a Nangate45 physical implementation flow.

![INT8 Systolic Array Accelerator architecture](architecture.svg)

The default 4×4 configuration runs an 8×8×8 multiplication in 76 device-busy cycles. The 8×8 configuration runs it in 31 at the same MAX_DIM. For a 4×4×4 multiplication the 4×4 takes 15 cycles and the 8×8 takes 27. These are Verilator cycle counts, with host cycles reported separately. The verification suite also runs a deterministic, two-layer quantized classifier using actual first-layer RTL outputs as the second-layer input. For counts, physical stages, area and timing follow each metric's source in [project.json](project.json). For the full measured and derived dataset use [benchmarks.json](benchmarks.json).

## Data contract

`project.json` uses `schema_version: 1`, and `benchmarks.json` uses `schema_version: 2`. Integrations can read `project.json` as the summary record and fetch `benchmarks.json` for charts or tables.

| Field | Contract |
| --- | --- |
| `slug`, `name`, `headline`, `summary` | Public display metadata. Keep the attribution with the summary. |
| `visuals[]` | Package-relative `src` and plain-language `alt`. The array lists available assets. |
| `verification` | Verilator operation count, checked output words, seed, detected faults and the 4×4 classifier result. |
| `selected_benchmarks.measurements[]` | Array side, matrix shape [M,N,K], Verilator busy cycles and useful MACs per busy cycle at MAX_DIM=8. |
| `implementation.configurations[]` | Array side, MAX_DIM, completed stage and physical estimates. Area is in µm², slack in ns, frequency in MHz and power in mW. Null means the metric is unavailable for that configuration. |
| `reproduce[]` | Shell commands to run at the repository root. |
| `resume_bullet_suggestions[]` | Suggested agent-assisted project descriptions. |
| `benchmarks.json` | Each entry includes observed RTL counters, counter-derived calculations, and analytical quantities. `physical_configurations` reports completed stages and stage-specific estimates. `post_route_estimates` contains extracted timing and eligible throughput projections. |

Evidence `source` paths refer to the producing repository root. Image paths refer to this package. The physical implementation uses an educational technology library and a typical-corner flow. The `fab0209` baseline configurations have extracted timing, checked GDSII hierarchy and a typical-corner 5 ns constraint. The stream deck reported 23 markers for 4×4 and four for 8×8. The `bd82257` refinement cleared the 8×8 spacing marker, leaving three antenna markers. Each stream count is separate from OpenROAD's router marker count. The baseline vectorless runs emitted activity-convergence warnings. The separate trace estimates evaluate the baseline netlists. [Refinement and activity method](../docs/REFINEMENT.md)

## Reproduce

From the INT8 Systolic Array Accelerator repository root, run `make setup`, `make test-mutations`, then `make benchmarks`. Use `make setup-pd` followed by `physical_design/run.sh 4 finish` and `physical_design/run.sh 4 drc` to reproduce the archived 4×4 stages. The [physical-design guide](../docs/PHYSICAL_DESIGN.md) names the prerequisites, tool pins, expected artifact directories and options for an 8×8 run. Run `python3 scripts/export_portfolio.py` to refresh this package from the checked-in results.
