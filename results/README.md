# Results and provenance

| Evidence | Contents |
| --- | --- |
| [RTL regression](verification/regression.json) | Configurations, seed, source hashes, output comparisons, coverage and mutation results |
| [MAX_DIM=16](verification/d16-scaling.json) and [MAX_DIM=32](verification/max-dim-32.json) | Supplemental RTL comparisons |
| [Mapped-gate report](verification/gate-4x4.json) and [recovery regression](verification/physical-resume-rtl.json) | Archived checks with distinct gate and RTL scopes |
| [RTL waveform](verification/waveform.vcd.gz) | Compressed simulation trace for one 4×4×4 job |
| [Counter analysis](benchmarks.json) and [software workload](software/workload.json) | RTL counters, projections, and Python fixed-point reference |
| [Baseline physical summary](physical/metrics.json) | Numerical Nangate45 stage, timing, area, and DRC results from `fab0209` |
| [Refined 8×8 summary](physical/refinement/8x8-oai221-x2/summary.json) | Timing, DRC, equivalence and SHA-256 identities from `bd82257` |
| [4×4](physical/refinement/activity/4x4/activity.json) and [8×8](physical/refinement/activity/8x8/activity.json) activity summaries | Trace-specific estimates on the **baseline** netlists |

`make test-mutations`, `make benchmarks` and `make physical-metrics` write local outputs. The [physical-design guide](../docs/PHYSICAL_DESIGN.md) explains how to regenerate restricted-to-local tool artifacts.
