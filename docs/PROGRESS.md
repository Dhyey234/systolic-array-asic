# Implementation record

| Phase | Delivered |
| --- | --- |
| 1. Specification | Signed arithmetic, memory map, synchronous reset, ready/valid contract, cycle schedule and counter definitions. |
| 2. Compute mesh | Synthesizable PE and parameterized output-stationary mesh, including independently valid skew and forwarding. |
| 3. Model and verification | Independent Python oracle, deterministic SV unit vectors, Verilator integration and coverage. The first 4×4 integration passed before the 8×8 verification and physical scale-up. |
| 4. Accelerator | Memory-mapped control, banked operand and accumulator scratchpads, tile sequencing, postprocessing and performance counters. |
| 5. Quantized workload | An 8→8→4 dense pattern classifier in float software, fixed-point software and RTL, including RTL output reuse. |
| 6. ASIC implementation | Pinned rootless tool environment, Nangate45 synthesis, floorplan and PDN, placement, CTS, and global routing for both arrays. Both arrays completed detailed routing, extracted STA, equivalence, GDSII export and stream DRC. The stream checks reported open antenna and library-cell markers. The [physical report](PHYSICAL_DESIGN.md) records the implementation stage and artifacts for each array. |
| 7. Benchmark analysis | 4×4 and 8×8 comparisons at matched buffer sizes, host overhead, local bandwidth, edge utilization, and physical area and timing estimates. |
| 8. Documentation | Register specification, architecture diagrams, verification record, learning exercises, interview preparation and portfolio export. |

The baseline uses a single command in flight, flop-backed banks and fixed tile timing. Possible extensions include SRAM replacement, input double buffering, adaptive edge drain and a pipelined requantizer. See [limitations](LIMITATIONS.md) and [design decisions](DESIGN_DECISIONS.md) for the experiments those changes would require.
