# INT8 Systolic Array Accelerator interview preparation

Describe the project as agent-assisted. Build and modify the design yourself before claiming the resulting experiments or implementation changes as your own. Use checked-in results when quoting specific latency, area or timing figures.

## Fundamental concepts

**What does INT8 × INT8 require?** Inputs span −128 to 127. The largest positive product is 16384, which needs 16 signed bits. `pe.sv` uses a signed 16-bit product, sign-extends it, and adds it into a wrapping INT32 register. At the largest supported K of 32, the operand-only magnitude is at most 524288. Bias can still cause wrap in a supported top-level job. The standalone PE can also accumulate beyond the matrix bound, which makes direct overflow testing practical.

**How are signed right shift and requantization different here?** Arithmetic right shift alone rounds negative non-integers toward negative infinity. INT8 Systolic Array Accelerator takes the 64-bit product's magnitude, retains the first discarded bit, rounds that magnitude up when the bit is one and restores the sign before sign-extension. This rounds half-way cases away from zero. For shift 1, +3 yields +2 and −3 yields −2. Values outside the INT8 range saturate after rounding.

**What is ready/valid?** A transfer happens only when both signals are high at the edge. Each producer holds its valid and payload stable until the receiver is ready. INT8 Systolic Array Accelerator puts one registered response between the host and the control logic. It can replace a response on the edge where the host consumes it, so continuous transfers need no bubbles. The bus can stall while computation continues.

## Architecture and RTL walkthrough

**Why output-stationary?** A PE holds the wide sum across all K steps, so only narrow operands traverse the mesh. The final row drain writes C once. A weight-stationary design can retain a weight tile for many activation batches. This workload model feeds both streams to a simple output grid and can quantify replay across rectangular tile shapes.

**Show that the operands align.** Activation row r is skewed r cycles and moves c steps east. Weight column c is skewed c cycles and moves r steps south. Both reach PE(r,c) at FEED step `k+r+c`. The last valid pair reaches PE(S−1,S−1) at `K−1+2(S−1)`, so the mesh needs `K+2(S−1)` total FEED cycles.

**Explain the address transform for W and the writeback transform for C.** The host sends row-major W[k,c]. The hardware chooses bank `c mod S` and index `floor(c/S)*D+k`; that keeps one consecutive K stream in every effective column lane. C[r,c] also selects `c mod S`, but an index of `r*(D/S)+floor(c/S)` makes each bank hold the matching columns for every result row. Using nonoverlapping row and column groups prevents one tile from overwriting another.

**What controls switching?** Data captures require valid and step at the PE/skew registers; a PE's sum requires both validity bits; disabled postprocessing forces the rescale input to zero. These synthesize as mapped logic and enables. An observed reduction in switching would require a defined workload and an activity-based power analysis.

**How does K tiling interact with activation and requantization?** The hardware consumes one complete K slice sequence per tile and applies postprocess during final writeback. A longer K can be partitioned in software by issuing raw jobs, adding the partial results modulo 2³² and then applying bias, ReLU and requantization once. Applying ReLU per partition loses negative contributions. Applying requantization per partition loses low-order information and may saturate early.

## Verification and debugging

**Why check more than the final matrix?** A correct matrix can coexist with a wrong counter, hidden extra cycles, illegal writes while busy or a changing response during a stall. The regression observes data through the host port, compares counters to separate timing arithmetic, checks transaction errors and resets, and uses assertions around response stability and scheduler invariants.

**What bug would a 1×1 smoke test miss?** If the final FEED cycle is dropped, PE(0,0) has long since produced the only live result. A full-size tile with a nonzero last product for PE(S−1,S−1) is sensitive to that cycle. A multi-tile rectangular case also checks bank addressing and preservation of previously written tiles.

**What would you debug if only negative results fail?** Isolate postprocess with requantization bypassed and check the PE product width and sign extension. Then use ±1 and ±3 with shift 1 to isolate tie behavior from multiplication. Finally use values just below and above both saturation thresholds and inspect the sign-extended result word through the bus. If it is a software comparison bug, the raw 32-bit result may be right while the host interprets it as unsigned.

**How can a counter be ahead of the actual MACs?** INT8 Systolic Array Accelerator credits a tile area of useful MACs when it injects a complete K slice. The wavefront performs the corresponding MACs on later FEED edges. After DONE, the count matches completed useful MACs. After reset, the job and its counters are discarded. A per-cycle retirement profile would require different instrumentation.

## Physical design and performance

**What is the distinction between cell area and die area?** Technology-mapped cell area sums library areas of logical cells. Placement and routing need additional whitespace, the power grid, clock buffers and routing tracks. The core and die bounding boxes capture physical footprint. A physical area comparison should name both its stage and metric.

**How do you estimate a frequency from STA?** At a stated clock period, worst setup slack is required arrival time minus actual arrival time. If the path stays the same and its required time moves one-for-one with period, an illustrative period is the constraint minus signed worst setup slack. A separately constrained implementation can yield a different placement, path, and frequency. Use routed parasitics and a disclosed corner before making a physical timing claim.

**What causes area scaling?** PE count grows as S². Forwarding and skew registers grow with the mesh, postprocessors grow with S, and the scratchpad data capacity grows with D². At fixed D, increasing S changes bank depth and mux logic even when stored bit count stays constant. Comparing two flows with different D conflates scratchpad and mesh effects.

**How would you choose between 4×4 and 8×8?** Evaluate real shape mix, K sizes, utilization, bank traffic, post-route timing and area. A 4×4×4 takes 15 busy cycles at side 4 and 27 at side 8 at the same clock. The same order reverses for an 8×8×8 tile-sized workload. Use MAC/s per area and full host cost only after identifying the timing corner and traffic model.

**How would you pipeline the postprocessor?** Its operations naturally split at the signed product and magnitude rounding/clamp boundaries. Carry the destination row, column validity, and mode bits with data. Drain the added writeback stages before asserting DONE, add exceptions and reset tests for a partially written pipeline, and compare the critical path and per-tile timing against the baseline.

## A five-minute design review

1. Draw the host request and response slot, A/W/bias banks, mesh and column epilogues. Explain how the FSM moves one job through SETUP, FEED and WRITE_ROWS. Show where backpressure stops the host and where data flows independently.
2. On the [wavefront](../assets/systolic-8x8.svg), trace the final sample when K=8. PE(7,7) sees it at FEED step 21. Counting step zero gives 22 FEED cycles, plus one SETUP and eight WRITE_ROWS cycles. The 4×4 handles the same job in four tiles of 19 cycles.
3. Explain the scaling tradeoff. The 8×8 uses four times the PE count and twice the epilogue lane count, with the same logical scratchpad capacity. On the 8×8×8 case it halves local operand reads from 256 to 128 bytes. On the 4×4×4 case the larger mesh pays eight extra drain cycles and four extra write cycles, taking 27 busy cycles instead of 15.
4. Close with evidence. The matched RTL runs each checked 115 jobs against the Python oracle. The larger `MAX_DIM=16` regression adds a third configuration. Name the latest completed implementation stage for each array and give the 5 ns target, library corner, and report source.

**Which path would you pipeline first?** The two saved global-route reports put the worst setup path between the writeback row selector and a result bank flip-flop. Inspect the row mux and epilogue in the actual netlist before choosing a register boundary. Pipeline the destination address and valid bits along with the data, then account for added retirement clocks in DONE and cycle counters. Also assess the predicted gain against the extra control and storage.

**Can you claim 200 MHz and 20.7 mW for the 8×8?** The 5 ns clock is the 200 MHz constraint. The global-route model reports +0.059 ns worst setup slack and about +1.28 ps worst hold slack there. The final extracted model reports +0.026 ns setup and +0.030 ns hold worst slack at that constraint. The final 20.409 mW vectorless diagnostic carries an activity-propagation convergence warning. [Physical stage evidence](PHYSICAL_DESIGN.md#recorded-stage-status)

**How do you demonstrate that physical optimization preserved logic?** Compare the synthesized and final logical netlists with the same standard-cell models. The pinned flow uses Kepler Formal LEC for this comparison when final reporting runs. Cite that check alongside the RTL oracle and the zero-delay mapped-gate regression. Each checks a different boundary.

**What does router DRC establish?** The detailed router checks geometry while assigning tracks and vias. KLayout runs a separate FreePDK45 rule deck on the merged GDSII. Report both marker counts and the deck version. Foundry signoff requires foundry-authorized rules, extraction and verification, including LVS and the required timing corners.

**Where could an SRAM macro change the schedule?** Operand banks currently read combinationally during FEED. A synchronous macro adds read latency, so the scheduler would need to prefetch or pipeline addresses and valid tags before lane skew. A real macro would also bring port, initialization, placement, power-grid and timing-library constraints.

## Independent exercises

1. Trace one stalled write and one simultaneous response replacement in a waveform. Explain which rising edge updates CSRs and what the response contains.
2. Add a full-tile impulse job whose only nonzero product reaches the last PE on the last FEED clock. Demonstrate recovery after disrupting the drain count in a scratch checkout.
3. Introduce an optional shorter edge-tile drain. Derive `K + active_rows + active_cols − 2` and confirm with a reference cycle count. Keep the row writeback count consistent with the design change.
4. Compare matched MAX_DIM routing runs with an alternative clock target. Explain any change in setup WNS, hold WNS, resized cell count, and wirelength.
5. Design a ping-pong buffer protocol on paper. For a write during compute, list whose bank is targeted, when a bank may be reused, and what a reset does to ownership. Write one assertion per invariant before changing the RTL.
