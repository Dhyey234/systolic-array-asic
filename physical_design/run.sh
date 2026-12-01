#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
size=${1:-4}
target=${2:-finish}
threads=${PD_THREADS:-2}

if [[ "$size" != 4 && "$size" != 8 ]] || (( $# > 2 )); then
    echo "Usage: physical_design/run.sh [4|8] [synth|floorplan|place|cts|grt|route|finish|drc]" >&2
    exit 2
fi
case "$target" in
    synth|floorplan|place|cts|grt|route|finish|drc) ;;
    *) printf 'Unknown physical-design target %s\n' "$target" >&2; exit 2 ;;
esac

if [[ ! "$threads" =~ ^[1-2]$ ]]; then
    echo "PD_THREADS must be an integer from 1 through 2." >&2
    exit 2
fi

work=/work/build/physical
design="nangate45/accelerator_${size}x${size}/base"
mkdir -p "$repo/build/physical"
runner="$repo/physical_design/exec-orfs.sh"
make_options=()
make_variables=("DESIGN_CONFIG=/work/physical_design/config.mk" "WORK_HOME=$work"
                "ARRAY_SIZE=$size" "NUM_CORES=$threads")

if [[ "${PD_RESUME_GRT:-0}" == 1 ]]; then
    if [[ "$target" != route && "$target" != finish && "$target" != drc ]]; then
        echo "PD_RESUME_GRT=1 requires route, finish or drc." >&2
        exit 2
    fi
    checkpoint="$work/results/$design/5_1_grt"
    for extension in odb sdc; do
        if [[ ! -s "$repo${checkpoint#/work}.$extension" ]]; then
            printf 'Missing global-route checkpoint %s.%s.\n' "$checkpoint" "$extension" >&2
            exit 2
        fi
    done
    make_options+=(-o "$checkpoint.odb")
fi

if [[ "$target" == drc ]]; then
    deck="$work/decks/FreePDK45_drc_${threads}worker.py"
    "$runner" bash -ceu '
        source=platforms/nangate45/drc/FreePDK45_drc.py
        [[ $(grep -c "^THREADS = [0-9][0-9]*$" "$source") == 1 ]]
        mkdir -p "$(dirname "$1")"
        sed "s/^THREADS = [0-9][0-9]*$/THREADS = $2/" "$source" > "$1.tmp"
        if cmp -s "$1.tmp" "$1"; then
            rm "$1.tmp"
        else
            mv "$1.tmp" "$1"
        fi
    ' drc-workers "$deck" "$threads"
    make_variables+=("KLAYOUT_DRC_FILE=$deck")
fi

# The OpenROAD thread count does not limit helper processes such as Kepler.
"$runner" python3 -c '
import os
import sys

limit, command = int(sys.argv[1]), sys.argv[2:]
cpus = sorted(os.sched_getaffinity(0))[:limit]
os.sched_setaffinity(0, cpus)
os.execvp(command[0], command)
' "$threads" make -j1 "${make_options[@]}" "$target" "${make_variables[@]}"

if [[ "$target" == finish ]]; then
    report="$repo/build/physical/reports/$design/gds_check.json"
    "$runner" python3 /work/physical_design/check_gds.py \
        "/work/build/physical/results/$design/6_final.gds" > "$report.tmp"
    mv "$report.tmp" "$report"
fi
