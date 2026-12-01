"""Run the 4×4 host regression against the mapped Nangate45 netlist."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
from shutil import copyfileobj
import subprocess

from verification.run import ROOT, VERIFICATION, build, integration_results, logged
from verification.run import verilator_environment, write_report
from verification.vectors import integration_vectors, operations


def netlist_for(build_dir: Path) -> Path:
    mapped = ROOT / "build/physical/results/nangate45/accelerator_4x4/base/1_2_yosys.v"
    if mapped.is_file():
        return mapped
    archive = ROOT / "results/physical/4x4/1_2_yosys.v.gz"
    if not archive.is_file():
        raise FileNotFoundError("Missing mapped 4×4 netlist. Run make synth before make gate-test.")
    mapped = build_dir / "mapped.v"
    with gzip.open(archive, "rb") as compressed, mapped.open("wb") as decompressed:
        copyfileobj(compressed, decompressed)
    return mapped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=ROOT / "results/local/verification/gate-4x4.json")
    parser.add_argument("--seed", type=int, default=1618033)
    args = parser.parse_args()
    if not 0 <= args.seed < 2**32:
        parser.error("Require a uint32 seed")

    base = ROOT / "build/verification/gate"
    base.mkdir(parents=True, exist_ok=True)
    report = {"schema_version": 1, "provenance": "Zero-delay Verilator mapped gate simulation",
              "array_size": 4, "max_dim": 8, "seed": args.seed, "status": "failed"}
    try:
        mapped = netlist_for(base)
        with mapped.open("rb") as stream:
            report["netlist_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        models = base / "cells.v"
        logged(
            [ROOT / "physical_design/exec-orfs.sh", "yosys", "-Q", "-q", "-p",
             "read_liberty -ignore_miss_func platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib; "
             f"write_verilog -noattr /work/{models.relative_to(ROOT)}"],
            base / "cells.log", dict(os.environ),
        )
        tool, env = verilator_environment()
        report["verilator"] = subprocess.check_output([tool, "--version"], env=env, text=True).strip()
        simulator = build(
            tool, env, base, "accelerator",
            ["--cc", "--exe", "--build", "--trace", "--trace-depth", "1", "--coverage-user",
             "--output-split", "8000", "--output-groups", "12", "-MAKEFLAGS", "OPT_FAST=-O0 OPT_SLOW=-O0",
             "-Wno-PINMISSING", "-Wno-PINCONNECTEMPTY",
             models, mapped, VERIFICATION / "interface_assertions.sv", VERIFICATION / "accelerator_tb.cpp"],
            jobs=1,
        )
        cases = operations(4, 8, args.seed, 96)
        vectors = base / "operations.txt"
        integration_vectors(vectors, cases)
        process = logged([simulator, "4", "8", str(args.seed), vectors], base / "run.log", env, cwd=base)
        result = integration_results(process.stdout, {case.name for case in cases}, 4, 8)
        for key in ("operation_count", "outputs_compared", "protocol", "completion_checks", "nn"):
            report[key] = result[key]
        report["nn"]["provenance"] = "Zero-delay gate simulation with mapped layer 1 outputs reused in layer 2"
        report["status"] = "passed"
        print(f"PASS 4×4 mapped gates: {report['operation_count']} operations, "
              f"{report['outputs_compared']} compared output words")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        report["failure"] = str(error)
        print(error)
    write_report(args.report, report)
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
