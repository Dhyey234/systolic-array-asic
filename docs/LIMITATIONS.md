# Limitations

- The host interface is a word-mapped synchronous peripheral with one outstanding response. An SoC integration needs a bus bridge, clock/reset integration, and access ordering appropriate to the surrounding system.
- A job fits into MAX_DIM in each dimension. The software can partition larger problems. For K partitions, final postprocessing occurs in software after INT32 partial sums are combined.
- Each preload word carries one scalar. The host and compute share a serialized job schedule and have no DMA or double buffering. On small jobs, transfer time can exceed busy cycles.
- Operand and result banks synthesize to registers and muxes. There is no SRAM compiler model, ECC, operand initialization tracking, or DMA protection. The host must provide every required input.
- Dense scheduling treats explicit zeros as useful valid data. The design has operand enables and scaler isolation without a sparse encoding or compressed execution path.
- Fixed edge-tile drain and writeback reserve slots for inactive lanes. The project measures the resulting overhead.
- The inference demo uses a deterministic synthetic classifier. Its agreement is a numerical demonstration for that workload.
- The project uses RTL simulation and open-library physical implementation estimates. There is no fabricated device, on-board measurement, scan insertion, production corner sweep, manufacturing DRC/LVS signoff, or package characterization.
