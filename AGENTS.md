# INT8 Systolic Array Accelerator development

Work from the repository root. Read [SPEC.md](docs/SPEC.md) for the host and numerical contracts. Keep the Python oracle independent of the RTL. When changing the scheduler or arithmetic, update their contracts, run the 4×4 regression, then run the 8×8 regression and regenerate any affected numbers and visuals.

Use one or two jobs per build under WSL. Keep downloaded software under `.tools/`, intermediates under `build/`, and local rerun evidence under `results/local/`. Use the pinned physical flow documented in [PHYSICAL_DESIGN.md](docs/PHYSICAL_DESIGN.md). Keep physical metrics traceable to the exact parameter set, constraints and stage. Report functional measurements, analytical projections, implementation estimates and silicon measurements with their provenance.

The separate portfolio website is outside this repository. Export data and visuals through `portfolio/`.
