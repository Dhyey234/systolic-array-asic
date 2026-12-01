# INT8 Systolic Array Accelerator hardware specification

## Functional contract

INT8 Systolic Array Accelerator computes (C = A × W) for signed INT8 matrices `A[M,K]` and `W[K,N]`. The result is a signed INT32 word. Each MAC and optional bias addition wrap modulo 2³². The optional operations run in the order bias, ReLU, then requantization. The bias is a signed INT32 scalar per output column. ReLU replaces negative wrapped sums with zero.

Requantization multiplies by a signed INT32 multiplier into a signed 64-bit product, divides by 2 to the power of the configured shift, rounds to nearest with ties away from zero, and clamps to [-128, 127]. The INT8 result is sign-extended to 32 bits. Examples with multiplier 1 and shift 1 are `3 → 2`, `-3 → -2`, and `-1 → -1`. With shift zero the division is exact. Negative multipliers are supported in hardware. Quantization utilities target symmetric quantization with zero point 0.

The top is `accelerator`. The default parameters are `ARRAY_SIZE=4` and `MAX_DIM=8`. Both are powers of two and supported geometry is `2 ≤ ARRAY_SIZE ≤ MAX_DIM ≤ 32`. The intended and regressed array sizes are 4 and 8. Each job requires `1 ≤ M,N,K ≤ MAX_DIM`. Larger logical problems can be partitioned in software. For K partitions, use raw INT32 partial results, combine with the same wrap semantics, then apply postprocessing once.

## Host interface

The request channel carries `req_valid`, `req_ready`, `req_write`, a 16-bit byte address `req_addr`, and `req_wdata[31:0]`. The response channel carries `rsp_valid`, `rsp_ready`, `rsp_rdata[31:0]`, and `rsp_error`. The host holds request payload stable while stalled. A transfer occurs on the rising edge of `clk` if the corresponding valid and ready are both high. A one-entry registered response accepts a new request on the same edge as an older response is consumed. It holds its payload stable while stalled. Command execution and memory writes occur on request acceptance. A read captures the pre-edge value. Successful writes and invalid requests produce zero response data. All accesses are full-word and word aligned.

`rst_n` is an active-low synchronous reset. While asserted it also holds `req_ready` low. Reset aborts a job, discards a pending response and clears control, flags, counters and array state. The buffers are uninitialized from the host's perspective. The host writes every required operand and enabled bias before START. The result window is readable only after job completion. Any successful write clears the previous DONE indication. Errors do not change job state.

| Byte address | Access | Definition |
| --- | --- | --- |
| `0x0000` | W | Write exactly 1 to START. Dimensions must be nonzero. |
| `0x0004` | R | STATUS. BUSY is bit 0, DONE is bit 1. |
| `0x0008` / `0x000C` / `0x0010` | R/W | M / N / K. Values 0 through MAX_DIM fit. Reset is 0. |
| `0x0014` | R/W | FLAGS. Bias, ReLU and requantization are bits 0, 1 and 2. |
| `0x0018` | R/W | Signed requantization multiplier. Reset is 1. |
| `0x001C` | R/W | Right shift from 0 through 31. Reset is 0. |
| `0x0020` | R | CAPS. Array size in bits [7:0], MAX_DIM in bits [15:8]. |
| `0x0024` | R | Busy cycles. |
| `0x0028` | R | Useful MACs credited on injection. Final value is M × N × K. |
| `0x002C` / `0x0030` | R | Activation / weight scalar buffer reads. |
| `0x0034` | R | Scalar result writes. Final value is M × N. |
| `0x0038` | R | Tiles completed, including partial tiles. |
| `0x003C` | R | FEED cycles including wavefront drain. |

| Window base | Access | Word index |
| --- | --- | --- |
| `0x1000` | W | `row * MAX_DIM + k` for A. Signed byte in bits [7:0]. |
| `0x2000` | W | `k * MAX_DIM + col` for W. Signed byte in bits [7:0]. |
| `0x3000` | W | `col` for 32-bit bias. |
| `0x4000` | R | `row * MAX_DIM + col` for C. Row and col must be inside M and N. |

A busy device accepts legal CSR reads. All writes while busy return `rsp_error`, as do invalid addresses, misaligned accesses, invalid field values, and premature output reads. The accelerator continues computing regardless of host response backpressure. Counters reset on START, update while busy, and retain their final values until START or reset.

## Tile execution and bandwidth

For array side `S`, tiles are visited in row-major order by output tile origin. A tile takes one SETUP cycle, `K + 2(S−1)` FEED cycles and S WRITE_ROWS cycles. The FEED phase injects input on the first K steps. The later steps wavefront-drain the array. The implementation reserves S write cycles even on a padded edge tile. No host transfer cycles are included in the busy cycle counter.

Let `TM = ceil(M/S)` and `TN = ceil(N/S)`. The total busy cycles are `TM * TN * (1 + K + 2*(S-1) + S)`. Logical activation reads are `M*K*TN`, and logical weight reads are `K*N*TM`. These are word values consumed, with one INT8 scalar per read. The output buffer receives `M*N` INT32 writes. The host bus carries 32 bits per accepted request or response, including 8-bit operand values packed into the low byte. With bias enabled, the host preloads `M*K + K*N + N` data words.
