"""Estimate workload-specific power on the baseline routed INT8 Systolic Array Accelerator netlist."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import re
import subprocess

from verification.run import ROOT, VERIFICATION, build, logged, verilator_environment
from verification.vectors import Operation, integration_vectors, matrix

SEED = 1618033


def container_path(path: Path) -> str:
    return f"/work/{path.relative_to(ROOT)}"


def retime_trace(source: Path, destination: Path) -> float:
    """Map the harness's ten ticks per clock to the routed 5 ns period."""
    last_timestamp = 0
    with source.open() as trace, destination.open("w") as retimed:
        for line in trace:
            if line.startswith("$timescale"):
                if not re.fullmatch(r"\$timescale\s+1ns\s+\$end\s*", line):
                    raise ValueError(f"Expected a 1 ns input tick, got {line.strip()}")
                line = "$timescale 100ps $end\n"
            if line.startswith("#"):
                last_timestamp = int(line[1:]) * 5
                line = f"#{last_timestamp}\n"
            retimed.write(line)
    if last_timestamp == 0:
        raise ValueError("No VCD time interval")
    return last_timestamp / 10


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("array", type=int, choices=(4, 8))
    args = parser.parse_args()
    tool, env = verilator_environment()
    runner = ROOT / "physical_design/exec-orfs.sh"
    work = ROOT / "build" / "refinement" / f"activity-{args.array}"
    work.mkdir(parents=True, exist_ok=True)
    database = ROOT / f"build/physical/results/nangate45/accelerator_{args.array}x{args.array}/base"
    cells = work / "cells.v"
    logged(
        [runner, "yosys", "-Q", "-q", "-p",
         "read_liberty -ignore_miss_func platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib; "
         f"write_verilog -noattr {container_path(cells)}"],
        work / "cells.log", env,
    )
    binary = build(
        tool, env, work, "accelerator",
        ["--cc", "--exe", "--build", "--trace", "--trace-depth", "1", "--trace-underscore",
         "--coverage-user", "--output-split", "8000", "--output-groups", "12",
         "-MAKEFLAGS", "OPT_FAST=-O0 OPT_SLOW=-O0", "-Wno-PINMISSING", "-Wno-PINCONNECTEMPTY",
         cells, database / "6_final.v", VERIFICATION / "interface_assertions.sv",
         VERIFICATION / "accelerator_tb.cpp"],
        jobs=2,
    )
    rng = random.Random(SEED)
    a, w = matrix(rng, 8, 8), matrix(rng, 8, 8)
    cases = (
        Operation("raw", a, w),
        Operation("fused", a, w, list(range(-4, 4)), relu=True, requantize=True, multiplier=3, shift=9),
    )
    result = {
        "array_size": args.array,
        "max_dim": 8,
        "shape_mnk": [8, 8, 8],
        "seed": SEED,
        "clock_period_ns": 5,
        "vcd_scope": "TOP/accelerator",
        "vcd_tick_ps": 100,
        "netlist_sha256": sha256(database / "6_final.v"),
        "spef_sha256": sha256(database / "6_final.spef"),
        "verilator": subprocess.check_output([tool, "--version"], env=env, text=True).strip(),
        "workloads": [],
    }
    for case in cases:
        vectors = work / f"{case.name}.txt"
        integration_vectors(vectors, [case])
        source = work / f"{case.name}.original.vcd"
        trace = work / f"{case.name}.vcd"
        sim = logged(
            [binary, str(args.array), "8", str(SEED), vectors, source],
            work / f"{case.name}.sim.log", env, cwd=work,
        )
        if f"PASS {case.name} " not in sim.stdout:
            raise RuntimeError(f"Oracle results were missing for {case.name}")
        duration = retime_trace(source, trace)
        report = work / f"{case.name}.power.json"
        log = logged(
            [runner, "env", f"PD_DATABASE={container_path(database)}", f"PD_TRACE={container_path(trace)}",
             f"PD_REPORT={container_path(report)}", "openroad", "-no_init", "-no_splash", "-threads", "2",
             "-exit", "/work/physical_design/refinement/activity_power.tcl"],
            work / f"{case.name}.power.log", env,
        )
        annotations = {key: int(count) for key, count in re.findall(
            r"^(vcd|unannotated)\s+(\d+)\s*$", log.stdout, re.MULTILINE
        )}
        if not annotations.get("vcd") or "unannotated" not in annotations:
            raise RuntimeError(f"Missing OpenSTA activity coverage for {case.name}")
        total = json.loads(report.read_text())["Total"]
        if not all(math.isfinite(watts) and watts >= 0 for watts in total.values()):
            raise RuntimeError(f"Invalid OpenSTA power values for {case.name}")
        result["workloads"].append({
            "name": case.name,
            "flags": case.flags,
            "duration_ns": duration,
            "vcd_sha256": sha256(trace),
            "oracle_vectors_sha256": sha256(vectors),
            "power_report": report.name,
            "annotation_pins": annotations,
            "power_watts": total,
            "estimated_window_energy_nj": duration * total["total"],
            "oracle_result": sim.stdout.strip(),
            "activity_convergence_warning": "STA-2402" in log.stdout,
        })
    (work / "activity.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
