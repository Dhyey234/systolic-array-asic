#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
size=${1:-4}
pixels=${PD_IMAGE_PIXELS:-2400}

if [[ "$size" != 4 && "$size" != 8 ]] || (( $# > 1 )); then
    echo "Usage: physical_design/render.sh [4|8]" >&2
    exit 2
fi

if [[ ! "$pixels" =~ ^[1-9][0-9]{2,3}$ ]]; then
    echo "PD_IMAGE_PIXELS must be between 100 and 9999." >&2
    exit 2
fi

design="nangate45/accelerator_${size}x${size}/base"
work=/work/build/physical
database=6_final.odb
routed=1
if [[ ! -f "$repo/build/physical/results/$design/$database" ]]; then
    database=3_place.odb
    routed=0
fi
if [[ ! -f "$repo/build/physical/results/$design/$database" ]]; then
    echo "Run physical_design/run.sh $size place before rendering." >&2
    exit 2
fi

exec "$repo/physical_design/exec-orfs.sh" env QT_QPA_PLATFORM=offscreen \
    "PD_DATABASE=$work/results/$design/$database" "PD_ROUTED=$routed" \
    "PD_IMAGE_DIR=$work/reports/$design" "PD_IMAGE_PIXELS=$pixels" \
    openroad -no_init -no_settings -threads 1 -exit /work/physical_design/render.tcl
