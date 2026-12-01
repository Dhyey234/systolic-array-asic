# Design decisions

| Decision | Reason and consequence |
| --- | --- |
| Output-stationary mesh | INT32 accumulators stay next to the multiplier for the entire K reduction. Weight and activation words replay across output tiles along orthogonal axes. |
| Per-lane register banks | Fixed, reproducible ASIC integration with the Nangate45 standard-cell flow. Bit capacity scales with MAX_DIM squared, and mux fan-in scales with bank depth. Macro integration would involve synchronous read latency, new constraints and compatible library views. |
| Independent valid tags | Zero is a legitimate operand. Out-of-bounds lanes and wavefront bubbles are explicit. A valid zero pair still counts as a useful dense MAC. |
| Fixed drain and row timing | The minimum fixed schedule follows the longest possible mesh path. Partial tiles reserve the same drain and write slots as full tiles. Counters expose the resulting utilization loss. |
| One postprocessor per column | This shares fixed-point arithmetic across rows while allowing all live columns of the active row to write together. Compared with one serial requantizer, area and pressure on the clock path may rise. |
| Ties away from zero | Sign and magnitude make signed half-way behavior symmetric. Saturation after rounding preserves the specified INT8 boundary. |
| Simple word-mapped port | A single synchronous request/response register supports backpressure and avoids the extra channel ordering required by AXI-Lite. An SoC adapter would implement bus-specific translation. |
| Local tools and Nangate45 | The educational library and OpenROAD flow allow reproducible physical estimation on the available WSL machine. This supports comparison at one library corner. |
| Register enables | PE and skew data hold through invalid steps, and the inactive rescale input is zero. Actual savings depend on vectors, synthesis and physical implementation. |

## Experiments supported by the baseline

A larger mesh raises peak MACs per cycle quadratically, but raises fill/drain cycles linearly and can add idle lanes for skinny matrices. The buffer capacity remains fixed for a matched MAX_DIM comparison, while the bank count and postprocess width change. A shorter path within the requantizer could improve setup slack at the cost of latency or extra registers. A synchronous SRAM could reduce area for large MAX_DIM, with a prefetch stage to maintain a complete slice per cycle. Double buffering could overlap bus traffic with compute at the cost of more storage and hazards to verify.

For a zero-skipping variant, valid tags should still follow the dense schedule unless both operand streams receive coordinated compression and alignment metadata. Local multiply or update suppression can reduce switching for valid zeros. It does not reduce the existing deterministic cycle count. A different dataflow should be compared on the same shape suite, counting replay traffic and keeping precision, clock constraints and library fixed.
