#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
mkdir -p "$repo/build/physical/block-area"
liberty=platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib

for top in pe postprocess; do
    "$repo/physical_design/exec-orfs.sh" yosys -Q -T -p \
        "read_verilog -sv /work/rtl/$top.sv;
         synth -top $top -noabc;
         dfflibmap -liberty $liberty;
         abc -liberty $liberty -script \"+strash;&get,-n;&nf;&put\";
         clean;
         tee -o /work/build/physical/block-area/$top.json stat -json -liberty $liberty" \
        >"$repo/build/physical/block-area/$top.log" 2>&1
done
