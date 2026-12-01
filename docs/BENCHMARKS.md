# INT8 Systolic Array Accelerator benchmarks

Run the Verilator regression, then analyze its counters. The analyzer checks the measured device counters against the independent tile schedule before writing a report. Python 3.10 or later suffices for the host software.

```sh
make test
make benchmarks
make workload
```

The commands write rerun reports and figures under `results/local/`. The archived RTL and baseline physical inputs are [regression.json](../results/verification/regression.json) and [metrics.json](../results/physical/metrics.json). The archived output is [benchmarks.json](../results/benchmarks.json). The figures show [RTL throughput](../assets/throughput.svg) and [RTL PE utilization](../assets/utilization.svg) at a common `MAX_DIM`.

Use the fixture generator to run a new matrix shape or inspect its exact register transactions. The default output is a JSON fixture with an ordered register transaction plan and signed expected values. The Verilator format runs through the same C++ driver used in regression.

```sh
python3 -m software.configure --shape 3 5 7 --max-dim 8 --bias --relu \
  --requantize --multiplier 105 --shift 13 --format verilator \
  --output build/custom/operation.txt
build/verification/a4-d8/Vaccelerator 4 8 2172 build/custom/operation.txt build/custom/fixture.vcd
```

## How to read the counters

| Metric | Basis |
| --- | --- |
| Device cycles | RTL BUSY cycles, including tile setup, feed and drain, and retirement |
| Host cycles | Serial test driver from first configuration request through the final output response, including operand preload, polling, and response consumption. Counter reads are excluded. |
| Useful MACs | `M × N × K` counted at operand injection. Invalid lanes and fill bubbles contribute zero. |
| MAC/cycle | Useful MACs divided by measured busy cycles or measured host cycles, as labeled |
| Device PE utilization | Useful MACs divided by device busy cycles and the number of PEs |
| Feed PE utilization | Useful MACs divided by measured feed-and-drain cycles and the number of PEs |
| Buffer occupancy | Actual matrix payload elements divided by `MAX_DIM²` for each matrix buffer |
| Local traffic | One byte per observed activation or weight read and four bytes per observed output write |
| Host A/B/C transfer | Four bytes per input or output word. The INT8 operand occupies the low byte. Bias, polling, configuration, and counters are extra. |
| Ideal peak | `S²` MAC/cycle for an S × S array. GOPS count two operations per MAC and require an assumed clock. |

Simulation measures cycles. The report's default 100 MHz is a common assumption for converting cycle ratios into GOPS or MB/s. Set `--clock-mhz` to change that projection. `physical_configurations` reports stage-specific implementation estimates and their source reports. `post_route_estimates` contains extracted timing and eligible analytical throughput projections.

## RTL results

Both variants below use `MAX_DIM=8`. Utilization includes every device-busy cycle. The host reads each output as a distinct memory-mapped response.

| Shape M × N × K | Busy cycles 4×4 / 8×8 | Useful MAC/cycle 4×4 / 8×8 | PE utilization 4×4 / 8×8 | Host cycles 4×4 / 8×8 |
| --- | ---: | ---: | ---: | ---: |
| 1 × 1 × 1 | 12 / 24 | 0.08 / 0.04 | 0.52% / 0.07% | 34 / 46 |
| 4 × 4 × 4 | 15 / 27 | 4.27 / 2.37 | 26.67% / 3.70% | 126 / 138 |
| 4 × 4 × 8 | 19 / 31 | 6.74 / 4.13 | 42.11% / 6.45% | 194 / 206 |
| 8 × 8 × 8 | 76 / 31 | 6.74 / 16.52 | 42.11% / 25.81% | 476 / 430 |
| 7 × 5 × 8 | 76 / 31 | 3.68 / 9.03 | 23.03% / 14.11% | 354 / 308 |

For 8 × 8 × 8, the larger array runs one tile instead of four. It achieves a 2.45× device-cycle speedup and a 1.11× host-cycle speedup. At a common assumed 100 MHz, the device rates project to 1.35 and 3.30 GOPS for the 4×4 and 8×8 arrays. Their ideal peaks at that clock are 3.20 and 12.80 GOPS. For 4 × 4 × 4, both arrays run one tile and the 4×4 uses 15 busy cycles versus 27 for the 8×8.

The 8 × 8 × 8 job fully uses the A, W, and C buffers at `MAX_DIM=8`. It reads 256 local INT8 bytes and writes 256 output bytes on the 4×4. The 8×8 reads 128 local INT8 bytes and writes the same result payload, giving 12.39 local payload bytes per busy cycle versus 6.74. For 7 × 5 × 8, occupancy is 87.50% in A, 62.50% in W, and 54.69% in C. The RTL counters match the tile-read and write formulas for every benchmark case.

At a matched `MAX_DIM=16`, 8 × 8 × 16 took 108 busy cycles on the 4×4 and 39 on the 8×8. The 15 × 13 × 16 job took 432 and 156 cycles. The 8×8 delivers 26.26 and 20.00 useful MAC/cycle respectively. Longer K amortizes fixed tile cycles. Edge tiles in the rectangular workload reduce utilization. [Supplemental regression](../results/verification/d16-scaling.json)

## Scaling and memory traffic

For array side `S`, each tile takes `1 + K + 2(S−1) + S` busy cycles. Increasing `S` reduces the number of tiles for a job with sufficiently large M and N. It also adds `3` scheduled busy cycles per additional lane on a single tile. This fixed cost affects short reductions and boundary tiles. Their inactive positions still take part in the schedule width. The 8×8 variant has four times as many PEs as the 4×4 variant, alongside twice as many input lanes per operand and twice as many output epilogue lanes.

A controller that drained each edge tile only through its last active MAC and retired only active rows would replace fixed `2(S−1)` and `S` costs with `active_rows + active_cols − 2` and `active_rows`. The analytical service time for 7 × 5 × 8 is then 66 busy cycles on 4×4 and 26 on 8×8. The existing controller takes 76 and 31 cycles. This projection assumes the same datapath and adds shape-dependent state transitions that would need retesting and timing analysis.

Activation data is reread along the column tile dimension, and weights are reread along the row tile dimension. For `ceil(M/S)` row tiles and `ceil(N/S)` column tiles, the expected local reads are `M × K × ceil(N/S)` activation bytes and `N × K × ceil(M/S)` weight bytes. The tile dataflow keeps partial sums in PE registers for the duration of K. The output bank receives `4 × M × N` bytes once per job. The total local traffic statistic excludes PE forwarding and physical memory fetch granularity. The buffer occupancy statistics track logical storage, independent of the repeated reads.

The serialized bus driver makes job setup and INT8 transport overhead visible. Packed writes, DMA, and overlapping input load with compute could change end-to-end throughput, and each would require a different interface implementation. Increasing `MAX_DIM` expands the addressable buffers and may allow fewer host jobs. The tile schedule for an unchanged in-range job depends on S and K, while its mapped buffer area and routing can depend on `MAX_DIM`.

## Physical estimates

At the same `MAX_DIM=8`, mapped cell area grows from 92,875.8 to 189,380 µm², or 2.04×. The 4×4 maps to 49,228 cells and the 8×8 to 104,734. Sequential elements account for 21.86% and 17.23% of mapped area respectively. Register storage for A, W, bias and C is fixed at 3,328 bits in both designs. The mesh has four times as many PEs on 8×8, and its row writeback has twice as many requantizers. [Local synthesis reproduction](PHYSICAL_DESIGN.md#reproduce-locally)

Both `fab0209` baseline `MAX_DIM=8` runs completed OpenRCX extraction at the 5 ns target with zero setup and hold failing endpoints. The table combines simulated device-cycle counters with area and clocks from the physical runs. All GOPS rows use two operations per MAC and device-busy time. [Physical checkpoints](PHYSICAL_DESIGN.md#recorded-stage-status)

| Metric for 8×8×8 | 4×4 | 8×8 |
| --- | ---: | ---: |
| RTL device-busy cycles | 76 | 31 |
| RTL PE utilization over those cycles | 42.11% | 25.81% |
| Final routed standard-cell area (mm²) | 0.09279 | 0.18891 |
| Placed standard-cell core utilization | 40.12% | 39.96% |
| Projected GOPS at the common 200 MHz constraint | 2.695 | 6.606 |
| Projected GOPS per routed cell mm² at 200 MHz | 29.04 | 34.97 |
| OpenSTA setup-frequency estimate (MHz) | 207.65 | 201.057 |
| Projected GOPS at the extracted setup-frequency estimate | 2.798 | 6.641 |

The wider array uses 2.04× the routed cell area and projects 2.45× the device throughput at the same clock for this shape. That yields 1.20× projected throughput per routed cell area. At the separately estimated clocks, the ratios are 2.37× for throughput and 1.17× per area. These estimates carry the single-corner STA assumptions and exclude host transfers. Independent GDSII DRC recorded remaining markers for both arrays. [Area and throughput chart](../assets/area-performance.svg)

A separate Yosys/ABC experiment mapped one standalone PE at 1,111.08 µm² and one standalone postprocessor at 9,800.50 µm². The archive recorded these scalar estimates. Reproduce the isolated technology mapping with `physical_design/block-area.sh`. The isolated modules have their own boundary and mapping assumptions. The full accelerator can optimize across those boundaries. A single shared postprocessor would retire S² scalars one per cycle for a full tile. At K=8 this would change a full tile from 19 to 31 busy cycles on 4×4, and from 31 to 87 on 8×8 by this schedule model. Keeping S postprocessors and pipelining the long arithmetic path would add registers and destination-valid state while retaining row-parallel writeback. [Local block-area reproduction](PHYSICAL_DESIGN.md#inspect-local-outputs)

## Neural workload

The demonstration uses a hand-designed 8→8→4 dense classifier for eight deterministic noisy 2×4 images. The hidden layer applies bias, ReLU and INT8 requantization. The output layer uses bias and INT8 requantization. The [standalone software evaluation](../results/software/workload.json) gives eight correct classifications for both floating-point and quantized execution and a mean absolute error of 0.00255 across the 32 dequantized logits. The Verilator regression reloads the observed layer-one outputs into layer two, verifies every output against the Python reference, and gets eight correct classifications in each regressed configuration.
