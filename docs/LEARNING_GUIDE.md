# Learn INT8 Systolic Array Accelerator from the inside out

Work through this guide with [SPEC.md](SPEC.md) open. Run each example before moving to the next hardware layer. When a value surprises you, write down which width, clock edge, or address transform you expected.

## 1. Start with the math

On paper, multiply the activation row `[-2, 3, 4]` by the weight column `[5, -6, 7]`. The signed products are `-10, -18, 28`, and the sum is 0. With bias -3 and a requantization multiplier of 1, shift 1, the raw requantized result is -2. With ReLU enabled, it is 0. Repeat that exercise with a bias just below INT32_MAX and positive inputs. The result can wrap negative before ReLU sees it.

Run the bit-exact model from the repository root.

```bash
python3 - <<'PY'
from software.reference import matmul

a = [[-2, 3, 4]]
w = [[5], [-6], [7]]
print(matmul(a, w, [-3], requantize=True, multiplier=1, shift=1))
print(matmul(a, w, [-3], relu=True, requantize=True, multiplier=1, shift=1))
PY
```

Read `software/reference.py` and compare its arithmetic to `rtl/postprocess.sv`. Python integers grow as needed. RTL signals have fixed widths, so the independent model explicitly restores the width at hardware-visible boundaries. Inspect `software/quantization.py` to see where a floating scale turns into a multiplier and shift. In deployment, the host knows the ratios between layer scales even though the compute block sees only integers.

**Exercise.** Predict the results of requantizing `[-255, -254, -3, -1, 0, 1, 3, 254, 255]` with multiplier 1 and shift 1. Find the first positive and negative values that require saturation. Say whether the bias overflow example should become positive if the code applies ReLU after requantization with multiplier -1.

## 2. Follow one multiply through the mesh

Open [pe.sv](../rtl/pe.sv). The combinational signed product uses 16 bits. When both valid bits and step are high on a rising edge, that product sign-extends into the INT32 accumulator. Forwarding captures independent activation and weight streams and moves each to a neighboring cell. A stale data value held under an invalid tag has no effect on the accumulator.

Now open [systolic_array.sv](../rtl/systolic_array.sv). The `g_skew` registers introduce lane-specific delay. The `g_row` and `g_col` loops elaborate at compile time into actual cells and wires. Use [the wavefront diagram](../assets/systolic.svg) to compute the first and last MAC at PE(1,2) in a K=4 tile. Write the arrival cycle separately for each operand. Both first operands arrive at FEED step 3, with the final pair at step 6.

**Exercise.** Make a scratch table indexed by FEED step, row, and column. Mark PE activity for K=2 with the tile restricted to M=3 and N=1. Distinguish a valid numerical zero from a disabled PE. Compare the number of marks with the expected MAC counter.

## 3. Trace the controller and memory ports

Read [accelerator.sv](../rtl/accelerator.sv) in this order.

1. Identify the request acceptance condition and the registered response. Draw two edges where a stalled response retains its payload, then show its replacement by a new request.
2. Decode one A word at a time. With S=4 and D=8, the host writes A[5,2] at `0x1000 + 4*(5*8+2) = 0x10A8`. Hardware places it at index 10 in bank 1.
3. Repeat for W[2,5] at `0x2054`. Its bank and bank index also equal 1 and 10. The internal weight layout is column-major by tile within its bank, although the host supplies row-major addresses.
4. Read the scheduler's four states. SETUP clears the mesh, FEED counts K injection steps plus fixed drain, and WRITE_ROWS presents one row per clock to the postprocessors. The last row advances the column tile, the row tile, or DONE.
5. Locate counters and derive their final values independently of the code. For M=5, N=6, K=7 on S=4, expect four tiles, 72 busy cycles, 210 MACs, 70 activation reads, 84 weight reads and 30 result writes.

**Exercise.** Calculate the host and bank address of C[5,5]. Then modify a copy of one test to use a result padding coordinate. Check that the request returns an error and that valid result words keep their previous values.

## 4. Verify a complete job

Run `make test-4`, then open [VERIFICATION.md](VERIFICATION.md). The driver issues the same host transactions an adapter would issue on hardware. Expected matrix values come from the Python model. Independently derived counts are checked at the end of every successful job. Directed cases check reset and protocol behavior, then seeded random cases increase shape and operand coverage.

Inspect the waveform produced by the selected K=4 traffic case. Start with clock, start acceptance, state, tile origins and FEED index. Check that the pre-edge register values are what the bus would sample. Add one internal PE's valid and accumulator to the viewer. Once the first output is written, the result-read transaction still waits for DONE.

**Exercise.** Build a mutation in an isolated worktree or an ignored copy of the source. Change a valid check, invert the weight sign, or terminate FEED one step earlier. Predict which directed shape will catch the bug, then run the 4×4 regression and compare the failing trace to your prediction.

## 5. Understand the quantized inference demo

The demo is a small two-layer dense classifier with deterministic synthetic inputs. A real RTL run commands the same accelerator for the first matrix multiply and signed quantization, reads the hidden INT8 values, then writes those exact values back as the next activation matrix. The software float baseline and fixed reference give separate numerical comparisons. Read the workload and verification outputs together so you can identify where weights, biases and multipliers originate and where prediction selection happens.

**Exercise.** Force one hidden layer to saturate by increasing its multiplier. Compare fixed-point logits, saturation counts and class agreement against the float model. Repeat with the default multiplier to recover the baseline.

## 6. Follow the design beyond RTL

Start with the [recorded stages](PHYSICAL_DESIGN.md#recorded-stage-status). Yosys and ABC map RTL operators to library cells. The floorplan sets the footprint and power grid. Placement legalizes cell positions, then CTS adds a clock tree and repairs timing. Global routing assigns approximate wire paths. Detailed routing chooses exact tracks and vias, and extraction calculates parasitics from that geometry. Use the [checkpoint diagram](../assets/implementation-flow.svg) to trace which files each stage consumes and writes.

1. Compare synthesis cell counts and area in the [baseline metrics](../results/physical/metrics.json). Both designs have 3,328 scratchpad bits at `MAX_DIM=8`. Count the processing elements and column postprocessors to explain the approximately 2.04× mapped area increase.
2. Run global routing locally and inspect `5_global_route.rpt`. Trace the setup path from `write_row[1]` to the result bank flop. Follow the row mux and postprocessing datapath in [accelerator.sv](../rtl/accelerator.sv) and [postprocess.sv](../rtl/postprocess.sv).
3. Compare the two hold paths and use the local `5_1_grt.json` for full-precision slack. Increasing the clock period generally helps setup. Same-edge hold depends on the relative launch and capture clock arrivals and minimum data delay.
4. Find `STA-2402` above the power table. The tool printed a power total after failing to converge on vectorless activity. To design a workload-specific power experiment, define the input distribution, load and compute duty cycle, and switching trace. Record the activity annotation and physical checkpoint alongside any resulting estimate.

Compare the final STA report against global routing at the same clock constraint. On the 8×8, extracted setup slack falls from about 59 ps to 26 ps, while hold slack rises from about 1.3 ps to 30.2 ps. Explain how maximum and minimum paths can respond differently to extracted wire and clock delays. A negative worst slack identifies the worst endpoint, and total negative slack describes the sum across failing endpoints in that check. Compare detailed-router markers with KLayout's stream markers separately. Find the synthesis-to-final equivalence result alongside the timing reports to verify that buffer insertion and timing repair preserved logic.

**Exercise.** Choose one checkpoint and explain exactly what its area, timing and wirelength describe. For a clock or density experiment, compare matched stages at the same `MAX_DIM` and record the changed constraints. Report extracted timing and router or stream DRC separately if the corresponding stages complete.

## 7. Read utilization and scaling together

Use [BENCHMARKS.md](BENCHMARKS.md) to separate busy cycles, estimated clock, and end-to-end host transfer cost. For a 4×4 array an 8×8×8 GEMM takes 76 busy cycles. An 8×8 array handles the same job in one 31-cycle tile. A 4×4×4 problem needs 15 and 27 cycles respectively, so the wider array loses on this small shape. Both results follow from the same fixed wavefront and writeback rules.

**Exercise.** Propose a reduction in edge-tile drain or writeback overhead. Derive the new cycle formula, change the independent performance model before touching RTL, and add a directed case where the prior schedule produced the same values through a different number of cycles.

## Self-check

- With multiplier 1 and shift 1, the requantization exercise produces `[-128, -127, -2, -1, 0, 1, 2, 127, 127]`. The first inputs that require clamping are +255 and −257. For a wrapped negative pre-activation, the implemented ReLU precedes multiplication, so even a negative multiplier receives zero. Moving ReLU after a multiplier of −1 can turn that negative pre-activation into a positive result.
- For K=2, M=3 and N=1, the live PEs are (0,0), (1,0) and (2,0). Each is active on two consecutive FEED steps starting at its row number. Six useful MACs are credited, including products with a valid zero operand.
- For S=4 and D=8, C[5,5] maps to byte address `0x40B4`, bank 1, index 11. It is readable after DONE only for a job with at least six rows and six columns.
- For the 8×8×8 job at `MAX_DIM=8`, the measured busy-cycle ratio is 76/31 ≈ 2.45. The serial driver sees 476/430 ≈ 1.11 across preload, polling and readback. Each ratio uses cycles measured at both array sizes.
