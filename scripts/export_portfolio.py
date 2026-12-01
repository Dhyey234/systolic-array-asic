#!/usr/bin/env python3
"""Produce the standalone portfolio data and selected visual assets."""
import json
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "portfolio"
VISUALS = {
    "architecture.svg": "INT8 Systolic Array Accelerator host, banked scratchpad, tile scheduler and processing array",
    "pe.svg": "Signed INT8 processing element and its local INT32 accumulator",
    "memory.svg": "Scratchpad bank addresses in the 4×4 reference configuration",
    "schedule.svg": "Cycle schedule for one K=4 tile on a 4×4 array",
    "systolic.svg": "Operand wavefront through a 4×4 processing array",
    "systolic-8x8.svg": "Operand wavefront through an 8×8 processing array",
    "implementation-flow.svg": "INT8 Systolic Array Accelerator checkpoint sequence from mapped cells to GDSII and stream DRC",
    "waveform.svg": "RTL simulation trace of one 4×4×4 tile",
    "throughput.svg": "Observed RTL throughput in useful MACs per busy cycle",
    "utilization.svg": "Processing-element utilization across matrix shapes",
    "area-performance.svg": "Routed cell area and throughput projected from static timing",
    "placement-4x4.png": "OpenROAD placement for the 4×4 configuration",
    "layout-4x4.png": "OpenROAD routed 4×4 layout, including signal and clock wiring",
    "layout-8x8.png": "OpenROAD routed 8×8 layout, including signal and clock wiring",
}


def read_data(relative_path: str) -> dict:
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def write_data(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                    encoding="utf-8")


def main() -> None:
    regression_path = "results/verification/regression.json"
    benchmark_path = "results/benchmarks.json"
    physical_path = "results/physical/metrics.json"
    regression = read_data(regression_path)
    benchmarks = read_data(benchmark_path)
    physical = read_data(physical_path)
    if (benchmarks["sources"]["physical_estimates"] != physical_path
            or benchmarks["sources"]["rtl_simulation"] != regression_path
            or benchmarks["physical_configurations"] != physical["configurations"]):
        raise ValueError("Regenerate the benchmarks from the tracked regression and physical reports")
    if regression["status"] != "passed":
        raise ValueError("The portfolio export needs a passing regression report")

    (PACKAGE / "assets").mkdir(exist_ok=True)
    visuals = []
    checked_layouts = {
        f"layout-{row['array_size']}x{row['array_size']}.png"
        for row in physical["configurations"] if row.get("final_outputs", {}).get("gds_hierarchy_checked")
    }
    has_area_chart = any(row["routed_cell_area_um2"] and row["estimated_peak_gops_at_post_route_fmax"]
                         for row in benchmarks["post_route_estimates"])
    for name, alt in VISUALS.items():
        source = ROOT / "assets" / name
        relative = name if name == "architecture.svg" else f"assets/{name}"
        if ((name == "area-performance.svg" and not has_area_chart)
                or (name.startswith("layout-") and name not in checked_layouts)):
            (PACKAGE / relative).unlink(missing_ok=True)
            continue
        if source.is_file():
            copyfile(source, PACKAGE / relative)
            visuals.append({"src": relative, "alt": alt})

    operation_count = sum(row["operation_count"] for row in regression["configurations"])
    output_count = sum(row["outputs_compared"] for row in regression["configurations"])
    measurements = [
        {
            "array_size": row["array_size"],
            "shape_mnk": row["shape_mnk"],
            "busy_cycles": row["observed_rtl_counters"]["cycles"],
            "useful_macs_per_cycle": row["derived_from_counters"]["macs_per_device_cycle"],
        }
        for row in benchmarks["measurements"]
        if row["shape_mnk"] in ([4, 4, 4], [8, 8, 8])
        and row["max_dim"] == 8 and row["case"] in ("bench_4x4x4", "bench_8x8x8")
    ]
    if len(measurements) != 4:
        raise ValueError("Missing one of the four matched-configuration matrix benchmarks")

    full_tile_cycles = {
        row["array_size"]: row["busy_cycles"] for row in measurements if row["shape_mnk"] == [8, 8, 8]
    }
    default = next(row for row in regression["configurations"]
                   if (row["array_size"], row["max_dim"]) == (4, 8))
    neural_network = default["nn"]
    bullets = [
        "INT8 Systolic Array Accelerator implements an agent-assisted configurable output-stationary "
        "systolic mesh, banked scratchpad, ready/valid host interface and fused fixed-point epilogue.",
        f"The RTL regression covered {operation_count} complete matrix operations and {output_count:,} output words across "
        "4×4 and 8×8 RTL configurations using a bit-exact Python oracle.",
        "The hardware counters record matrix shape sensitivity. The 8×8×8 workload took "
        f"{full_tile_cycles[4]} busy cycles on 4×4 and {full_tile_cycles[8]} on 8×8 in Verilator.",
    ]
    routed = [row for row in physical["configurations"] if row["routed_cell_area_um2"] is not None]
    if len(routed) == 2 and all(row.get("final_outputs", {}).get("gds_hierarchy_checked") for row in routed):
        bullets.append("Both baseline array sizes reached routed layout. The project recorded extracted "
                       "timing and cell area, and reported router and independent stream DRC results.")

    project = {
        "schema_version": 1,
        "slug": "siltmac",
        "name": "INT8 Systolic Array Accelerator",
        "headline": "A banked INT8 systolic accelerator in SystemVerilog",
        "summary": "Output-stationary 4×4 and 8×8 SystemVerilog arrays with INT32 accumulation, "
                   "bias, ReLU, and rounded saturating requantization. Independent Python modeling, "
                   "Verilator verification and an OpenROAD Nangate45 flow accompany the RTL.",
        "attribution": "Agent-assisted design, implementation, verification and documentation.",
        "technologies": ["SystemVerilog", "Python", "Verilator", "Yosys/Slang", "OpenROAD", "Nangate45"],
        "benchmarks_file": "benchmarks.json",
        "visuals": visuals,
        "verification": {
            "provenance": regression["provenance"],
            "source": regression_path,
            "seed": regression["seed"],
            "matrix_operations": operation_count,
            "output_words_compared": output_count,
            "mutants_detected": sum(result["status"] == "killed" for result in regression["mutations"]),
            "classifier_samples": neural_network["samples"],
            "classifier_correct": neural_network["matched_labels"],
        },
        "selected_benchmarks": {
            "provenance": "Measured device-busy counters in Verilator RTL simulation, matched MAX_DIM=8",
            "source": benchmark_path,
            "measurements": measurements,
        },
        "implementation": {
            "provenance": "OpenROAD/Yosys Nangate45 physical implementation estimates",
            "source": physical_path,
            "baseline_archive_revision": physical.get("archive_revision"),
            "refinement_source": "results/physical/refinement/8x8-oai221-x2/summary.json",
            "activity_power_documentation": "docs/REFINEMENT.md#activity-derived-power",
            "platform": physical["platform"],
            "corner": physical["corner"],
            "power_note": "Baseline vectorless activity did not converge. The separate trace estimates use baseline netlists.",
            "configurations": [
                {
                    **{key: row[key] for key in (
                        "array_size", "max_dim", "stage", "target_period_ns", "synth_cell_count",
                        "synth_cell_area_um2", "cts_repair_lec_passed", "routed_cell_area_um2",
                        "setup_worst_slack_ns", "hold_worst_slack_ns", "estimated_fmax_mhz",
                    )},
                    "detailed_route_status": row["detailed_route"]["status"],
                    "routed_stdcell_utilization": row.get("routed_stdcell_utilization"),
                    "final_outputs": row.get("final_outputs"),
                    "router_drc_violations": row["route_drc_violations"],
                    "klayout_drc_items": row.get("klayout_drc_item_count"),
                    "synthesis_to_final_lec_passed": row.get("synthesis_to_final_lec_passed"),
                    "global_route": {
                        key: value for key, value in row["stage_estimates"].get("global_route", {}).items()
                        if key != "reported_vectorless_power_mw"
                    },
                    "estimated_power_mw": (row["estimated_power_mw"]
                                           if row["power_activity_propagation_converged"] else None),
                }
                for row in physical["configurations"]
            ],
        },
        "reproduce": ["make setup", "make test-mutations", "make setup-pd",
                      "physical_design/run.sh 4 finish", "physical_design/run.sh 4 drc",
                      "physical_design/run.sh 8 finish", "physical_design/run.sh 8 drc",
                      "make physical-metrics", "make benchmarks"],
        "resume_bullet_suggestions": bullets,
    }
    write_data(PACKAGE / "project.json", project)
    write_data(PACKAGE / "benchmarks.json", benchmarks)


if __name__ == "__main__":
    main()
