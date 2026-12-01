"""Build and run the Verilator unit, integration, and optional mutation suites."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from software.workload import workload
from verification.vectors import integration_vectors, operations, unit_vectors


ROOT = Path(__file__).resolve().parents[1]
VERIFICATION = ROOT / "verification"
RTL = sorted((ROOT / "rtl").glob("*.sv"))
DEFAULT_CONFIGS = [(4, 8), (8, 8), (8, 16)]
COUNTERS = (
    "cycles", "macs", "act_reads", "weight_reads", "output_writes", "tiles", "feed_cycles",
    "host_cycles", "start_to_last_result_cycles", "response_stall_cycles",
)


def verilator_environment() -> tuple[Path, dict[str, str]]:
    env = dict(os.environ)
    suite = ROOT / ".tools" / "oss-cad-suite"
    deb = ROOT / ".tools" / "verilator-deb" / "usr"
    requested = env.get("VERILATOR")
    if requested:
        installed = shutil.which(requested)
        if not installed:
            raise RuntimeError(f"VERILATOR is not executable: {requested}")
        candidate = Path(installed).resolve()
        if candidate == deb / "bin" / "verilator":
            env["VERILATOR_ROOT"] = str(deb / "share" / "verilator")
        return candidate, env
    for candidate, root in (
        (suite / "bin" / "verilator", None),
        (deb / "bin" / "verilator", deb / "share" / "verilator"),
    ):
        if candidate.is_file():
            if root is not None:
                env["VERILATOR_ROOT"] = str(root)
            return candidate, env
    installed = shutil.which("verilator")
    if installed:
        return Path(installed), env
    raise RuntimeError("Verilator missing. Install it or run make setup.")


def logged(
    command: list[str | Path],
    log_file: Path,
    env: dict[str, str],
    *,
    cwd: Path = ROOT,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    process = subprocess.run(
        command, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=600,
    )
    log_file.write_text(process.stdout, encoding="utf-8")
    if check and process.returncode != 0:
        last = "\n".join(process.stdout.splitlines()[-15:])
        raise RuntimeError(f"Command exited {process.returncode}. Log: {log_file}\n{last}")
    return process


def build(
    tool: Path,
    env: dict[str, str],
    directory: Path,
    top: str,
    args: list[str | Path],
    jobs: int,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    logged(
        [tool, "-j", str(jobs), "--assert", "--timescale-override", "1ns/1ns",
         "--top-module", top, "--Mdir", directory, *args],
        directory / "build.log", env,
    )
    return directory / f"V{top}"


def run_units(
    tool: Path, env: dict[str, str], directory: Path, array: int, seed: int, jobs: int,
) -> dict[str, int]:
    run_args = ["--binary", "--timing", f"-GARRAY_SIZE={array}",
                *[path for path in RTL if path.stem != "accelerator"], VERIFICATION / "unit_tb.sv"]
    binary = build(tool, env, directory, "unit_tb", run_args, jobs)
    unit_vectors(directory, array, seed)
    test = logged([binary, f"+vectors={directory}"], directory / "run.log", env, cwd=directory)
    counts: dict[str, int] = {}
    for line in test.stdout.splitlines():
        if line.startswith("UNIT "):
            _, name, count = line.split()
            counts[name] = int(count)
    if counts.keys() != {"pe", "systolic_array", "postprocess"}:
        raise RuntimeError("Unit simulator omitted test records")
    return counts


def accelerator_binary(
    tool: Path,
    env: dict[str, str],
    directory: Path,
    array: int,
    max_dim: int,
    jobs: int,
    rtl: list[Path] = RTL,
) -> Path:
    args = ["--cc", "--exe", "--build", "--trace", "--coverage-line", "--coverage-user",
            f"-GARRAY_SIZE={array}", f"-GMAX_DIM={max_dim}", *rtl,
            VERIFICATION / "interface_assertions.sv", VERIFICATION / "accelerator_tb.cpp"]
    return build(tool, env, directory, "accelerator", args, jobs)


def integration_results(
    stdout: str, expected_names: set[str], array: int, max_dim: int,
) -> dict:
    rows = []
    predictions = []
    summary = {}
    for line in stdout.splitlines():
        tag, *data = line.split() if line.strip() else [""]
        if tag == "PASS":
            name, m, n, k, *stats = data
            rows.append({"name": name, "shape": [int(m), int(n), int(k)],
                         **dict(zip(COUNTERS, map(int, stats), strict=True))})
        elif tag == "PROTOCOL":
            swap, stall = map(int, data)
            if swap != 1 or stall < 1:
                raise RuntimeError("Directed simultaneous handshake or response stall was not observed")
            summary["protocol"] = {
                "simultaneous_response_and_request": swap,
                "directed_blocked_response_cycles": stall,
                "reset_during_compute_and_held_response": 1,
            }
        elif tag == "COMPLETION":
            summary["completion_checks"] = True
        elif tag == "PREDICTIONS":
            predictions = list(map(int, data[1:]))

    names = {row["name"] for row in rows}
    if names != expected_names or len(rows) != len(expected_names):
        raise RuntimeError("Missing or duplicate integration test results")
    if summary.keys() != {"protocol", "completion_checks"}:
        raise RuntimeError("Missing protocol test results")

    coverage: dict[str, Counter[str]] = {
        key: Counter() for key in ("m", "n", "k", "row_tiles", "column_tiles", "output_boundary",
                                   "response_backpressure_observed")
    }
    for row in rows:
        m, n, k = row["shape"]
        for dim, value in zip(("m", "n", "k"), (m, n, k), strict=True):
            coverage[dim][str(value)] += 1
        coverage["row_tiles"][str((m + array - 1) // array)] += 1
        coverage["column_tiles"][str((n + array - 1) // array)] += 1
        coverage["output_boundary"][("row_tail" if m % array else "row_full") + "_" +
                                    ("column_tail" if n % array else "column_full")] += 1
        coverage["response_backpressure_observed"][str(row["response_stall_cycles"] > 0).lower()] += 1

    if predictions:
        labels = workload().labels
        scores = [prediction == label for prediction, label in zip(predictions, labels, strict=True)]
        summary["nn"] = {
            "provenance": "RTL Verilator simulation with actual layer 1 outputs reused in layer 2",
            "predictions": predictions,
            "labels": labels,
            "matched_labels": sum(scores),
            "samples": len(labels),
        }

    return {
        "array_size": array,
        "max_dim": max_dim,
        "operation_count": len(rows),
        "outputs_compared": sum(row["shape"][0] * row["shape"][1] for row in rows),
        "coverage": {name: dict(bins) for name, bins in coverage.items()},
        "cases": rows,
        **summary,
    }


def collect_code_coverage(path: Path) -> dict:
    hit_lines: Counter[str] = Counter()
    line_points: Counter[str] = Counter()
    cover_hits: Counter[str] = Counter()
    with path.open() as stream:
        for row in stream:
            if not row.startswith("C '"):
                continue
            record, hits = row[3:].rstrip().rsplit("' ", 1)
            fields = dict(field.split("\x02", 1) for field in record.split("\x01")[1:])
            source = Path(fields["f"])
            count = int(hits)
            # Older Verilator records encode the coverage type in the page name.
            coverage_type = fields.get("t") or fields["page"].partition("/")[0].removeprefix("v_")
            if coverage_type == "line" and source.parent == ROOT / "rtl":
                line_points[source.name] += 1
                hit_lines[source.name] += int(count > 0)
            elif coverage_type == "user":
                cover_hits[fields["o"]] += count
    if not line_points or not all(cover_hits[name] for name in
                                 ("stalled_response", "response_request_swap")):
        raise RuntimeError("Expected RTL line points and interface coverpoint hits")
    return {
        "raw_file": os.path.relpath(path, ROOT),
        "line_points": {name: {"hit": hit_lines[name], "total": total}
                        for name, total in sorted(line_points.items())},
        "interface_cover_hits": dict(sorted(cover_hits.items())),
    }


def run_integration(tool: Path, env: dict[str, str], args: argparse.Namespace, array: int,
                    max_dim: int) -> dict:
    directory = args.build_dir / f"a{array}-d{max_dim}"
    binary = accelerator_binary(tool, env, directory, array, max_dim, args.jobs)
    cases = operations(array, max_dim, args.seed, args.cases)
    vectors = directory / "operations.txt"
    planned_coverage = integration_vectors(vectors, cases)
    sim_args = [binary, str(array), str(max_dim), str(args.seed)]
    test = logged([*sim_args, vectors], directory / "run.log", env, cwd=directory)
    summary = integration_results(test.stdout, {case.name for case in cases}, array, max_dim)
    summary["coverage"].update(planned_coverage)
    summary["verilator_coverage"] = collect_code_coverage(directory / "coverage.dat")

    if args.waveforms:
        trace_vectors = directory / "waveform.txt"
        target = next(case for case in cases if case.name == "bench_4x4x4")
        integration_vectors(trace_vectors, [target])
        waveform = directory / "waveform.vcd"
        logged([*sim_args, trace_vectors, waveform], directory / "waveform.log", env, cwd=directory)
        summary["waveform"] = os.path.relpath(waveform, ROOT)
    return summary


def run_mutations(tool: Path, env: dict[str, str], args: argparse.Namespace) -> list[dict]:
    results = []
    for name, module, original, mutated in (
        ("unsigned_mac", "pe", "product = a_in * w_in;", "product = a_in * $unsigned(w_in);"),
        ("requant_truncation", "postprocess", "rounded = shifted[64:1] + {63'd0, shifted[0]};",
         "rounded = shifted[64:1];"),
    ):
        directory = args.build_dir / "mutations" / name
        directory.mkdir(parents=True, exist_ok=True)
        source = ROOT / "rtl" / f"{module}.sv"
        contents = source.read_text(encoding="utf-8")
        if contents.count(original) != 1:
            raise RuntimeError(f"Could not apply mutation {name} exactly once")
        changed = directory / source.name
        changed.write_text(contents.replace(original, mutated), encoding="utf-8")
        binary = accelerator_binary(
            tool, env, directory, 4, 8, args.jobs, [changed if path == source else path for path in RTL],
        )
        vectors = directory / "directed.txt"
        integration_vectors(vectors, operations(4, 8, args.seed, 0)[:8])
        test = logged(
            [binary, "4", "8", str(args.seed), vectors], directory / "run.log", env, check=False,
            cwd=directory,
        )
        mismatch = next((line for line in test.stdout.splitlines() if "ORACLE_MISMATCH" in line), None)
        if test.returncode != 1 or not mismatch:
            raise RuntimeError(f"Mutation {name} did not fail with an oracle mismatch")
        results.append({"name": name, "status": "killed", "failure": mismatch})
        print(f"PASS mutation {name} detected")
    return results


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--array", type=int, choices=[4, 8], action="append")
    parser.add_argument("--max-dim", type=int, choices=[4, 8, 16, 32])
    parser.add_argument("--seed", type=int, default=1618033)
    parser.add_argument("--cases", type=int, default=96, help="Random matrix operations per configuration")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--build-dir", type=Path, default=ROOT / "build" / "verification")
    parser.add_argument("--report", type=Path, default=ROOT / "results" / "local" / "verification" / "regression.json")
    parser.add_argument("--waveforms", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--mutation", action="store_true")
    args = parser.parse_args()
    args.build_dir = args.build_dir.resolve()
    if not 0 <= args.seed < 2**32 or args.cases < 0 or args.jobs < 1:
        parser.error("Require a uint32 seed, a nonnegative case count, and at least one job")
    configs = DEFAULT_CONFIGS if args.array is None and args.max_dim is None else [
        (array, args.max_dim or 8) for array in (args.array or [4, 8])
    ]
    if any(array > dim for array, dim in configs):
        parser.error("Array size cannot exceed maximum dimension")

    digest = hashlib.sha256()
    for path in RTL:
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    report = {
        "schema_version": 1,
        "provenance": "Verilator RTL simulation",
        "seed": args.seed,
        "random_cases_per_configuration": args.cases,
        "rtl_sha256": digest.hexdigest(),
        "status": "failed",
        "configurations": [],
        "mutations": [],
    }
    try:
        verilator, env = verilator_environment()
        report["verilator"] = subprocess.check_output([verilator, "--version"], env=env, text=True).strip()
        units = {}
        for array, max_dim in configs:
            if array not in units:
                units[array] = run_units(verilator, env, args.build_dir / f"units-a{array}",
                                         array, args.seed, args.jobs)
            configuration = run_integration(verilator, env, args, array, max_dim)
            configuration["unit_checks"] = units[array]
            report["configurations"].append(configuration)
            print(f"PASS {array}x{array} MAX_DIM={max_dim}: "
                  f"{configuration['operation_count']} operations, "
                  f"{configuration['outputs_compared']} output words")
        if args.mutation:
            report["mutations"] = run_mutations(verilator, env, args)
        report["status"] = "passed"
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        report["failure"] = str(error)
        print(error)
    write_report(args.report, report)
    print(f"Report written to {args.report}")
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
