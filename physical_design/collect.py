#!/usr/bin/env python3
"""Export ORFS metrics, reports and artifact hashes for completed stages."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build" / "physical"
PHYSICAL = ROOT / "physical_design"

DATABASES = (
    "1_2_yosys.v", "1_synth.odb", "2_floorplan.odb", "3_place.odb",
    "4_cts.odb", "5_1_grt.odb", "5_1_grt.sdc", "5_2_route.odb", "5_2_route.sdc",
    "5_2_route-failed.odb", "5_2_route-failed.sdc", "5_route.odb", "6_1_fill.odb",
    "6_final.v", "6_final.odb", "6_final.def", "6_final.spef", "6_final.sdc", "6_final.gds",
)
ESTIMATE_STAGES = {
    "place": ("3_place.odb", "3_5_place_dp.json", "detailedplace", "placement parasitics"),
    "cts": ("4_cts.odb", "4_1_cts.json", "cts", "placement parasitics, propagated clock"),
    "global_route": (
        "5_1_grt.odb", "5_1_grt.json", "globalroute", "global-route parasitics, propagated clock",
    ),
}
ARCHIVE_FILES = ("1_2_yosys.v", "2_floorplan.odb", "6_final.def", "6_final.gds")


def read_metrics(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def finite(metrics, key, factor=1):
    value = metrics.get(key)
    if isinstance(value, (int, float)) and math.isfinite(value):
        return value * factor
    return None


def file_evidence(path, relative_to=ROOT):
    with path.open("rb") as stream:
        sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "path": str(path.relative_to(relative_to)),
        "size_bytes": path.stat().st_size,
        "sha256": sha256,
    }


def snapshot(paths, directory):
    directory.mkdir(parents=True, exist_ok=True)
    for path in paths:
        if path is not None and path.is_file():
            shutil.copyfile(path, directory / path.name)


def archive_artifacts(databases, directory, output):
    archive_list = []
    for name in ARCHIVE_FILES:
        source = databases / name
        if not source.is_file():
            continue
        path = directory / (name + ".gz")
        with source.open("rb") as raw, path.open("wb") as stream:
            with gzip.GzipFile(filename="", mode="wb", fileobj=stream, compresslevel=6, mtime=0) as zipped:
                shutil.copyfileobj(raw, zipped)
        archive_list.append(file_evidence(path, output))
    return archive_list


def stage_estimates(databases, logs):
    estimates = {}
    for stage, (database, report, prefix, model) in ESTIMATE_STAGES.items():
        if not (databases / database).is_file() or not (metrics := read_metrics(logs / report)):
            continue
        power = finite(metrics, f"{prefix}__power__total", 1000)
        estimates[stage] = {
            "source_report": report,
            "timing_model": model,
            "cell_count": finite(metrics, f"{prefix}__design__instance__count"),
            "cell_area_um2": finite(metrics, f"{prefix}__design__instance__area"),
            "die_area_um2": finite(metrics, f"{prefix}__design__die__area"),
            "setup_worst_slack_ns": finite(metrics, f"{prefix}__timing__setup__ws"),
            "hold_worst_slack_ns": finite(metrics, f"{prefix}__timing__hold__ws"),
            "setup_total_negative_slack_ns": finite(metrics, f"{prefix}__timing__setup__tns"),
            "hold_total_negative_slack_ns": finite(metrics, f"{prefix}__timing__hold__tns"),
            "setup_clock_skew_ns": finite(metrics, f"{prefix}__clock__skew__setup"),
            "reported_vectorless_power_mw": power,
            "power_activity_propagation_converged": (
                not bool(metrics.get(f"{prefix}__flow__warnings__count:STA-2402"))
                if power is not None else None
            ),
        }
        if stage == "global_route":
            estimates[stage]["global_wirelength_um"] = finite(
                metrics, "globalroute__repair_timing__global_route__wirelength"
            )
    return estimates


def routing_log(logs, output):
    for name in ("5_2_route.tmp.log", "5_2_route.log"):
        try:
            lines = (logs / name).read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        break
    else:
        return None, []

    (output / name).write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf-8")
    iterations = []
    iteration = None
    for line in lines:
        if match := re.search(r"DRT-0195.*Start (\d+)\w* .* iteration", line):
            iteration = int(match[1])
        elif iteration is not None and (match := re.search(r"DRT-0199.*Number of violations = (\d+)", line)):
            iterations.append({"index": iteration, "violations": int(match[1])})
    return name, iterations


def drc_items(path):
    categories = Counter()
    for _, element in ElementTree.iterparse(path, events=("end",)):
        if element.tag == "item":
            categories[element.findtext("category", default="").strip("'")] += 1
            element.clear()
    return dict(sorted(categories.items()))


def nonempty(path):
    return path.is_file() and path.stat().st_size > 0


def collect_configuration(size, period, output, archive, assets):
    design = Path("nangate45") / f"accelerator_{size}x{size}" / "base"
    databases = WORK / "results" / design
    logs = WORK / "logs" / design
    reports = WORK / "reports" / design

    synth_metrics_path = logs / "1_synth.json"
    route_metrics_path = logs / "5_2_route.json"
    finish_metrics_path = logs / "6_report.json"
    synth = read_metrics(synth_metrics_path)
    if not synth or not (databases / "1_synth.odb").is_file():
        return None

    directory = output / f"{size}x{size}"
    directory.mkdir(parents=True, exist_ok=True)
    route_log, iterations = routing_log(logs, directory)
    routed = nonempty(databases / "5_route.odb")
    detailed_routed = routed or nonempty(databases / "5_2_route.odb")
    incomplete_attempt = not detailed_routed and route_log is not None
    route = read_metrics(route_metrics_path) if detailed_routed else {}
    timing_report = reports / "6_finish.rpt"
    extracted = all(nonempty(path) for path in (
        databases / "6_final.spef", logs / "6_report.log", timing_report, finish_metrics_path,
    ))
    finish = read_metrics(finish_metrics_path) if extracted else {}
    stream = nonempty(databases / "6_final.gds")
    stage = next((name for name, reached in (
        ("finish", extracted and stream), ("extracted_sta", extracted),
        ("route", routed), ("detailed_route", detailed_routed),
        ("global_route", (databases / "5_1_grt.odb").is_file()), ("cts", (databases / "4_cts.odb").is_file()),
        ("place", (databases / "3_place.odb").is_file()),
        ("floorplan", (databases / "2_floorplan.odb").is_file()), ("synth", True),
    ) if reached))
    drc_report = reports / "6_drc_count.rpt"
    drc_db = reports / "6_drc.lyrdb"
    hierarchy = reports / "gds_check.json"
    drc_complete = stream and nonempty(drc_db) and nonempty(drc_report)
    drc_categories = drc_items(drc_db) if drc_complete else None
    cts_equivalence = logs / "4_rsz_lec_check.log"
    final_equivalence = logs / "6_final_lec_check.log"
    final_lec_passed = None
    if final_equivalence.is_file():
        verification_log = final_equivalence.read_text()
        if "Circuits are IDENTICAL" in verification_log:
            final_lec_passed = True
        elif "Found difference" in verification_log:
            final_lec_passed = False
    setup_slack = finite(finish, "finish__timing__setup__ws")
    power_converged = None
    if finite(finish, "finish__power__total") is not None:
        power_converged = not (
            finish.get("finish__flow__warnings__count:STA-2402")
            or "STA-2402" in timing_report.read_text()
        )
    cts_lec_passed = None
    if (databases / "4_cts.odb").is_file() and cts_equivalence.is_file():
        cts_lec_passed = "Circuits are IDENTICAL" in cts_equivalence.read_text()

    result = {
        "array_size": size,
        "max_dim": 8,
        "stage": stage,
        "detailed_route": {
            "status": (
                "completed" if detailed_routed else "incomplete" if incomplete_attempt else "unrecorded"
            ),
            "log": route_log,
            "incomplete_attempt_log": route_log if incomplete_attempt else None,
            "optimization_iterations": iterations,
        },
        "final_outputs": {
            "extracted_sta": extracted,
            "gds_generated": stream,
            "gds_hierarchy_checked": stream and nonempty(hierarchy),
            "klayout_drc_completed": drc_complete,
        },
        "stage_estimates": stage_estimates(databases, logs),
        "target_period_ns": period,
        "target_frequency_mhz": round(1000.0 / period, 6),
        "synth_cell_count": finite(synth, "synth__design__instance__count"),
        "synth_cell_area_um2": finite(synth, "synth__design__instance__area"),
        "routed_cell_count": finite(finish, "finish__design__instance__count__stdcell"),
        "routed_cell_area_um2": finite(finish, "finish__design__instance__area__stdcell"),
        "filler_cell_count": finite(finish, "finish__design__instance__count__class:fill_cell"),
        "total_placed_instance_count": finite(finish, "finish__design__instance__count"),
        "die_area_um2": finite(finish, "finish__design__die__area"),
        "core_area_um2": finite(finish, "finish__design__core__area"),
        "routed_stdcell_utilization": finite(finish, "finish__design__instance__utilization__stdcell"),
        "setup_worst_slack_ns": setup_slack,
        "setup_wns_ns": min(0, setup_slack) if setup_slack is not None else None,
        "setup_total_negative_slack_ns": finite(finish, "finish__timing__setup__tns"),
        "hold_worst_slack_ns": finite(finish, "finish__timing__hold__ws"),
        "hold_total_negative_slack_ns": finite(finish, "finish__timing__hold__tns"),
        "setup_violation_count": finite(finish, "finish__timing__drv__setup_violation_count"),
        "hold_violation_count": finite(finish, "finish__timing__drv__hold_violation_count"),
        "estimated_fmax_mhz": finite(finish, "finish__timing__fmax", 1e-6),
        "estimated_power_mw": finite(finish, "finish__power__total", 1000),
        "reported_vectorless_power_components_mw": {
            name: finite(finish, f"finish__power__{name}__total", 1000)
            for name in ("internal", "switching", "leakage")
        },
        "power_activity_propagation_converged": power_converged,
        "route_drc_violations": finite(route, "detailedroute__route__drc_errors"),
        "routed_wirelength_um": finite(route, "detailedroute__route__wirelength"),
        "router_antenna_net_violations": finite(route, "detailedroute__antenna__violating__nets"),
        "router_antenna_pin_violations": finite(route, "detailedroute__antenna__violating__pins"),
        "klayout_drc_value_count": int(drc_report.read_text()) if drc_complete else None,
        "klayout_drc_item_count": sum(drc_categories.values()) if drc_categories is not None else None,
        "klayout_drc_items_by_category": drc_categories,
        "cts_repair_lec_passed": cts_lec_passed,
        "synthesis_to_final_lec_passed": final_lec_passed,
    }

    artifacts = [databases / name for name in DATABASES]
    artifacts += [reports / name for name in ("5_route_drc.rpt", "drt_antennas.log",
                                              "6_drc.lyrdb", "gds_check.json")]
    result["artifacts"] = [file_evidence(path) for path in artifacts if nonempty(path)]
    snapshot(
        [
            synth_metrics_path, reports / "synth_stat.txt", reports / "synth_check.txt",
            logs / "1_2_yosys.log", logs / "2_4_floorplan_pdn.json", logs / "3_5_place_dp.json",
            logs / "4_1_cts.json", cts_equivalence, logs / "5_1_grt.json",
            reports / "5_global_route.rpt",
            route_metrics_path if detailed_routed else None,
            finish_metrics_path if extracted else None,
            logs / "6_report.log" if extracted else None,
            reports / "5_route_drc.rpt" if detailed_routed else None,
            reports / "drt_antennas.log" if detailed_routed else None,
            timing_report if extracted else None, drc_report if drc_complete else None,
            logs / "6_drc.log" if drc_complete else None, hierarchy if stream else None,
            final_equivalence,
        ],
        directory,
    )
    if archive:
        result["archives"] = archive_artifacts(databases, directory, output)
    if assets:
        assets.mkdir(parents=True, exist_ok=True)
        for image, name in (("placement.png", "placement"), ("routed.png", "layout")):
            if (reports / image).is_file():
                shutil.copyfile(reports / image, assets / f"{name}-{size}x{size}.png")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "local" / "physical")
    parser.add_argument("--archive", type=int, choices=(4, 8), action="append", default=[])
    parser.add_argument("--assets", type=Path, help="also copy rendered PNGs to this directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    toolchain = dict(
        line.split("=", 1)
        for line in (PHYSICAL / "toolchain.env").read_text().splitlines()
        if line and not line.startswith("#")
    )
    period_pattern = re.compile(r"^set clk_period ([0-9.]+)$", re.MULTILINE)
    period = float(period_pattern.search((PHYSICAL / "constraints.sdc").read_text()).group(1))
    configurations = [
        result
        for size in (4, 8)
        if (
            result := collect_configuration(size, period, args.output, size in args.archive, args.assets)
        ) is not None
    ]
    if not configurations:
        parser.error("no completed synthesis results under build/physical")

    inputs = sorted((ROOT / "rtl").glob("*.sv"))
    inputs += [PHYSICAL / name for name in ("config.mk", "constraints.sdc", "toolchain.env")]
    payload = {
        "schema_version": 1,
        "platform": "nangate45",
        "corner": "typical",
        "voltage_v": 1.1,
        "temperature_c": 25,
        "power_activity": "vectorless OpenSTA defaults, at the target clock period",
        "orfs_image": toolchain["ORFS_IMAGE"],
        "orfs_revision": toolchain["ORFS_REVISION"],
        "source_artifacts": [file_evidence(path) for path in inputs],
        "configurations": configurations,
    }
    destination = args.output / "metrics.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    temporary.replace(destination)
    print(destination)


if __name__ == "__main__":
    main()
