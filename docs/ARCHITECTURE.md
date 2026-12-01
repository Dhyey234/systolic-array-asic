# Architecture

![INT8 systolic accelerator architecture](../assets/architecture.svg)

The accelerator has a single job scheduler and a banked scratchpad. The host preloads operands through a word-mapped port, sets the dimensions and postprocessing mode, then starts a job. The scheduler feeds one K slice per cycle into a square systolic array. Activations travel east, weights travel south, and each processing element (PE) holds one output's INT32 sum. A row of completed sums goes through one postprocessor per column and into the result banks.

| Module | Responsibility |
| --- | --- |
| [accelerator.sv](../rtl/accelerator.sv) | Host protocol, CSRs, bank address transforms, tile controller, row writeback and performance counters |
| [systolic_array.sv](../rtl/systolic_array.sv) | Lane skew, nearest-neighbor operand and valid signals, unrolled mesh |
| [pe.sv](../rtl/pe.sv) | Signed INT8 multiplication, modulo-INT32 accumulation and registered operand forwarding |
| [postprocess.sv](../rtl/postprocess.sv) | Bias, ReLU, signed fixed-point rounding and saturating INT8 conversion |

## Systolic execution

![4×4 systolic operand propagation](../assets/systolic.svg)

[8×8 operand wavefront](../assets/systolic-8x8.svg)

At FEED step k, the controller presents `A[tile_m+r,k]` to row lane r and `W[k,tile_n+c]` to column lane c. Inactive edge lanes carry invalid tags. Input skew contributes r cycles to the activation and c cycles to the weight. The mesh adds c cycles from the west and r cycles from the north. Both operands reach PE(r,c) on step `k+r+c`. Starting a tile clears accumulator and pipeline state. FEED advances all links and the skew registers. PE accumulation requires both incoming valid bits, and forwarding registers update their data only on valid. During the drain, invalid tags keep advancing, while the last valid products travel to the far corner.

![Processing element](../assets/pe.svg)

The design keeps the accumulation loop within a PE and delivers output to a 32-bit scratchpad. This removes repeated wide partial-sum transfers between the mesh and scratchpad. A weight-stationary design would be an alternative for reuse of a persistent weight tile across activation batches. INT8 Systolic Array Accelerator rereads activations across column tiles and weights across row tiles. This reuse trade-off is visible in the read counters.

## Memory banking

![INT8 Systolic Array Accelerator memory hierarchy](../assets/memory.svg)

For side `S` and buffer stride `D`, activation word `(r,k)` lives in bank `r mod S` at index `floor(r/S)*D+k`. Weight word `(k,c)` lives in bank `c mod S` at index `floor(c/S)*D+k`. Accumulator word `(r,c)` lives in bank `c mod S` at index `r*(D/S)+floor(c/S)`. Bias word c uses the same bank as the matching weight and result at index `floor(c/S)`. Each input bank supplies one byte per active lane during injection. Each destination bank accepts one 32-bit result per active column during a row write. The 4×4, D=8 configuration uses four banks per matrix and stores 64 activations, 64 weights, 64 INT32 results, and eight INT32 biases. Add 16 INT32 PE accumulators and the operand forwarding and skew registers.

The transfer phase is intentionally coarse. Host writes are forbidden during compute, output reads wait for completion, and CSR reads remain available. This removes data buffer read/write arbitration from compute and makes the single-job transaction model easy to verify. The front-end register slice permits continuous one-word transactions when the requester and responder both stay ready.

## Schedule

![Cycle-by-cycle execution for K=4](../assets/schedule.svg)

K is the complete reduction for each hardware tile. The K-to-array timing contract and address map are in [SPEC.md](SPEC.md). The postprocessors are shared across rows. One wide signed multiplier per physical column lane keeps writeback to S clocks while tying postprocess area to the side length of the array. Valid row/column qualifiers isolate the scaler outside active requantization windows. Data register enables and valid gating limit idle switching. Technology mapping determines the actual implementation of enables and clock distribution.

## Physical implementation

![INT8 Systolic Array Accelerator physical checkpoint sequence](../assets/implementation-flow.svg)

The flow implements the same parameterized accelerator across the two array sizes. The saved stage reports track physical effects such as clock buffers and wire delay. The [physical design record](PHYSICAL_DESIGN.md) gives the per-array results and resume commands.
