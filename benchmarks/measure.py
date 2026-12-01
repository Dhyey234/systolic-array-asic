"""Analyze measured RTL counters and optional post-route estimates."""

import argparse
import json
from math import ceil, isfinite
from pathlib import Path

from software.schedule import output_tiles


DEFAULT_REGRESSION = Path("results/verification/regression.json")
DEFAULT_PHYSICAL = Path("results/physical/metrics.json")
DEFAULT_OUTPUT = Path("results/benchmarks.json")


def analysis(array_size: int, max_dim: int, case: dict, frequency_mhz: float) -> dict:
    m, n, k = case["shape"]
    pe_count = array_size**2
    tile_rows = ceil(m / array_size)
    tile_columns = ceil(n / array_size)
    expected_tiles = tile_rows * tile_columns
    expected_feed_cycles = expected_tiles * (k + 2 * (array_size - 1))
    expected_cycles = expected_feed_cycles + expected_tiles * (1 + array_size)
    # Hypothetical controller stops each edge tile after the last active MAC
    # and last active retirement row, without changing inputs or bank bandwidth.
    shape_trimmed_cycles = sum(1 + (k + tile.rows + tile.columns - 2) + tile.rows
                               for tile in output_tiles(m, n, array_size))
    expected = {
        "cycles": expected_cycles,
        "macs": m * n * k,
        "act_reads": m * k * tile_columns,
        "weight_reads": n * k * tile_rows,
        "output_writes": m * n,
        "tiles": expected_tiles,
        "feed_cycles": expected_feed_cycles,
    }
    measured = {counter: case[counter] for counter in expected}
    for key in ("host_cycles", "start_to_last_result_cycles", "response_stall_cycles"):
        measured[key] = case[key]
    if any(measured[counter] != value for counter, value in expected.items()):
        raise ValueError(f"schedule disagrees with {array_size}x{array_size} {case['name']}: "
                         f"{measured} vs {expected}")

    cycles = measured["cycles"]
    macs = measured["macs"]
    local_read_bytes = measured["act_reads"] + measured["weight_reads"]
    local_output_bytes = 4 * measured["output_writes"]
    macs_per_cycle = macs / cycles
    host_macs_per_cycle = macs / measured["host_cycles"]
    return {
        "case": case["name"],
        "shape_mnk": [m, n, k],
        "array_size": array_size,
        "max_dim": max_dim,
        "observed_rtl_counters": measured,
        "analytical_expected_counters": expected,
        "derived_from_counters": {
            "macs_per_device_cycle": macs_per_cycle,
            "macs_per_host_cycle": host_macs_per_cycle,
            "macs_per_feed_cycle": macs / measured["feed_cycles"],
            "device_pe_utilization": macs_per_cycle / pe_count,
            "feed_pe_utilization": macs / (measured["feed_cycles"] * pe_count),
            "local_a_b_read_bytes": local_read_bytes,
            "local_c_write_bytes": local_output_bytes,
            "local_read_bytes_per_feed_cycle": local_read_bytes / measured["feed_cycles"],
            "local_traffic_bytes_per_device_cycle": (local_read_bytes + local_output_bytes) / cycles,
            "projected_device_gops_at_assumed_clock": 2 * macs_per_cycle * frequency_mhz / 1000,
            "projected_host_gops_at_assumed_clock": 2 * host_macs_per_cycle * frequency_mhz / 1000,
            "projected_local_bandwidth_mb_per_s_at_assumed_clock":
                (local_read_bytes + local_output_bytes) / cycles * frequency_mhz,
        },
        "analytical": {
            "peak_macs_per_cycle": pe_count,
            "peak_gops_at_assumed_clock": 2 * pe_count * frequency_mhz / 1000,
            "peak_local_a_b_read_bytes_per_cycle": 2 * array_size,
            "peak_local_c_write_bytes_per_cycle": 4 * array_size,
            "dense_host_matrix_payload_bytes": m * k + n * k + 4 * m * n,
            "host_matrix_bus_data_bytes": 4 * (m * k + n * k + m * n),
            "activation_buffer_fraction": m * k / max_dim**2,
            "weight_buffer_fraction": n * k / max_dim**2,
            "accumulator_buffer_fraction": m * n / max_dim**2,
            "activation_read_amplification": tile_columns,
            "weight_read_amplification": tile_rows,
            "inactive_tile_output_slots": expected_tiles * pe_count - m * n,
            "skew_and_drain_cycles": expected_tiles * 2 * (array_size - 1),
            "clear_and_store_cycles": expected_tiles * (1 + array_size),
            "hypothetical_shape_trimmed_tile_cycles": shape_trimmed_cycles,
            "cycles_spent_on_fixed_edge_padding": expected_cycles - shape_trimmed_cycles,
        },
    }


def _comparisons(entries: list[dict]) -> list[dict]:
    by_key = {(entry["case"], tuple(entry["shape_mnk"]), entry["max_dim"], entry["array_size"]): entry
              for entry in entries}
    comparisons = []
    for (name, shape, max_dim, array), smaller in by_key.items():
        if array != 4 or (name, shape, max_dim, 8) not in by_key:
            continue
        larger = by_key[name, shape, max_dim, 8]
        left, right = (entry["observed_rtl_counters"] for entry in (smaller, larger))
        comparisons.append({
            "case": name,
            "shape_mnk": list(shape),
            "max_dim": max_dim,
            "device_cycle_speedup_8x8_over_4x4": left["cycles"] / right["cycles"],
            "host_cycle_speedup_8x8_over_4x4": left["host_cycles"] / right["host_cycles"],
        })
    return comparisons


def _physical_scaling(points: list[dict]) -> list[dict]:
    by_config = {(point["array_size"], point["max_dim"]): point for point in points}
    ratios = []
    for (size, max_dim), smaller in by_config.items():
        if size != 4 or (8, max_dim) not in by_config:
            continue
        larger = by_config[8, max_dim]
        entry = {"max_dim": max_dim}
        for key in ("synth_cell_area_um2", "routed_cell_area_um2", "estimated_fmax_mhz",
                    "estimated_8x8x8_gops_at_post_route_fmax", "estimated_8x8x8_gops_per_routed_mm2",
                    "estimated_8x8x8_gops_at_target", "estimated_8x8x8_gops_at_target_per_routed_mm2"):
            left, right = smaller.get(key), larger.get(key)
            entry[f"{key}_ratio_8x8_over_4x4"] = right / left if left and right is not None else None
        ratios.append(entry)
    return ratios


def summarize(regression: dict, physical: dict | None, frequency_mhz: float) -> dict:
    if regression.get("status") != "passed":
        raise ValueError("benchmark analysis requires a passing RTL regression")
    if not isfinite(frequency_mhz) or frequency_mhz <= 0:
        raise ValueError("assumed clock must be finite and positive")
    entries = [analysis(config["array_size"], config["max_dim"], case, frequency_mhz)
               for config in regression["configurations"] for case in config["cases"]
               if case["name"].startswith("bench_")]
    if not entries:
        raise ValueError("the regression contains no bench_ cases")

    physical_configurations = physical["configurations"] if physical is not None else []
    physical_points = []
    scaling_points = []
    workload_by_config = {(entry["array_size"], entry["max_dim"]): entry
                          for entry in entries if entry["shape_mnk"] == [8, 8, 8]}
    for config in physical_configurations:
        extracted = config.get("final_outputs", {}).get("extracted_sta", config["stage"] == "finish")
        if not extracted:
            scaling_points.append(config)
            continue
        fmax = config.get("estimated_fmax_mhz")
        area = config.get("routed_cell_area_um2")
        timing_met = all(config[key] is not None and config[key] >= 0 for key in (
            "setup_worst_slack_ns", "hold_worst_slack_ns",
        ))
        router_drc_clean = config.get("route_drc_violations") == 0
        projection_clock = fmax if timing_met and router_drc_clean else None
        peak = 2 * config["array_size"]**2 * projection_clock / 1000 if projection_clock is not None else None
        workload = workload_by_config.get((config["array_size"], config["max_dim"]))
        projected_workload = projected_at_target = None
        if workload is not None and timing_met and router_drc_clean:
            gops_per_mhz = 2 * workload["derived_from_counters"]["macs_per_device_cycle"] / 1000
            if projection_clock is not None:
                projected_workload = projection_clock * gops_per_mhz
            projected_at_target = config["target_frequency_mhz"] * gops_per_mhz
        point = {
            "array_size": config["array_size"],
            "max_dim": config["max_dim"],
            "stage": config["stage"],
            "routed_cell_area_um2": area,
            "estimated_fmax_mhz": fmax,
            "setup_and_hold_met_at_target": timing_met,
            "router_drc_clean": router_drc_clean,
            "target_frequency_mhz": config["target_frequency_mhz"],
            "estimated_8x8x8_gops_at_target": projected_at_target,
            "estimated_8x8x8_gops_at_target_per_routed_mm2": (
                projected_at_target * 1e6 / area if projected_at_target is not None and area else None
            ),
            "estimated_peak_gops_at_post_route_fmax": peak,
            "estimated_peak_gops_per_routed_mm2": (peak * 1e6 / area
                                                   if peak is not None and area else None),
            "estimated_8x8x8_gops_at_post_route_fmax": projected_workload,
            "estimated_8x8x8_gops_per_routed_mm2": (projected_workload * 1e6 / area
                                                    if projected_workload is not None and area else None),
        }
        physical_points.append(point)
        scaling_points.append({**config, **point})
    return {
        "schema_version": 2,
        "design": "INT8 Systolic Array Accelerator",
        "assumed_clock_mhz": frequency_mhz,
        "operations_per_mac": 2,
        "measurement_notes": {
            "observed_rtl_counters": "Verilator execution and hardware CSRs; a cycle has no wall-clock duration.",
            "derived_from_counters": "Calculated from observed cycles and transfer counts; GOPS and MB/s use the assumed clock.",
            "analytical": "Formula based on dimensions, fixed skew/retirement schedule, and bus width.",
            "host_matrix_bus_data_bytes": "A/B/C only, excluding control, status, bias, and counter transactions.",
            "physical_configurations": "Stage-specific Yosys and OpenROAD estimates. "
                                       "Vectorless power values with a convergence warning are diagnostic.",
            "post_route_estimates": "Extracted timing and cell area. GOPS projections require setup and hold "
                                    "to meet the target and zero detailed-router violations. "
                                    "Peak GOPS assumes every MAC is active. Stream DRC is reported separately.",
        },
        "measurements": entries,
        "comparisons": _comparisons(entries),
        "physical_platform": physical.get("platform") if physical is not None else None,
        "physical_corner": physical.get("corner") if physical is not None else None,
        "physical_configurations": physical_configurations,
        "post_route_estimates": physical_points,
        "physical_scaling": _physical_scaling(scaling_points),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regression", type=Path, default=DEFAULT_REGRESSION)
    parser.add_argument("--physical", type=Path, default=DEFAULT_PHYSICAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--charts", type=Path)
    parser.add_argument("--clock-mhz", type=float, default=100.0)
    args = parser.parse_args()
    try:
        regression = json.loads(args.regression.read_text(encoding="utf-8"))
        physical = json.loads(args.physical.read_text(encoding="utf-8")) if args.physical.exists() else None
        report = summarize(regression, physical, args.clock_mhz)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    report["sources"] = {"rtl_simulation": str(args.regression),
                         "physical_estimates": str(args.physical) if physical is not None else None}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    if args.charts is not None:
        from benchmarks.visualize import write_charts

        write_charts(report, args.charts)
    print(f"{len(report['measurements'])} RTL benchmark cases → {args.output}")


if __name__ == "__main__":
    main()
