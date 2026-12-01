"""Draw standalone SVG charts from the machine-readable benchmark report."""

from pathlib import Path
from xml.sax.saxutils import escape


WIDTH = 1120
INK = "#142c32"
MUTED = "#4a6267"
GRID = "#dce5e2"
COLORS = {4: "#176d65", 8: "#9c471d"}


def _text(x: float, y: float, value: str, *, size: int = 16, color: str = INK,
          anchor: str = "start", weight: int = 400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" fill="{color}" font-size="{size}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{escape(value)}</text>')


def _line(x1: float, y1: float, x2: float, y2: float, color: str = GRID) -> str:
    return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{color}" fill="none"/>'


def _header(height: int, title: str, subtitle: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-labelledby="title description" font-family="Inter, Arial, sans-serif">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="description">{escape(subtitle)}</desc>',
        f'<rect width="{WIDTH}" height="{height}" rx="16" fill="#f8fbfa"/>',
        _text(46, 58, title, size=32, weight=700),
        _text(46, 90, subtitle, color=MUTED),
    ]


def _legend(items: list[tuple[str, str]], y: int) -> list[str]:
    lines = []
    x = 56
    for label, color in items:
        lines.append(f'<rect x="{x}" y="{y - 12}" width="14" height="14" rx="3" fill="{color}"/>')
        lines.append(_text(x + 22, y, label, size=14, color=MUTED))
        x += 30 + 8 * len(label)
    return lines


def _entry_groups(entries: list[dict]) -> tuple[int, dict[tuple[str, tuple[int, ...]], list[dict]]]:
    common_dims = {item["max_dim"] for item in entries if item["array_size"] == 4}
    common_dims &= {item["max_dim"] for item in entries if item["array_size"] == 8}
    max_dim = min(common_dims or {item["max_dim"] for item in entries})
    groups: dict[tuple[str, tuple[int, ...]], list[dict]] = {}
    for item in entries:
        if item["max_dim"] == max_dim:
            key = item["case"], tuple(item["shape_mnk"])
            groups.setdefault(key, []).append(item)
    return max_dim, groups


def _bar_chart(entries: list[dict], utilization: bool) -> str:
    max_dim, groups = _entry_groups(entries)
    quantity = "device_pe_utilization" if utilization else "macs_per_device_cycle"
    scale = 100 if utilization else 1
    title = "Systolic processing element utilization" if utilization else "Systolic matrix multiply throughput"
    subtitle = (f"Useful work during device-busy cycles · Verilator RTL regression · MAX_DIM = {max_dim}")
    maximum = 100 if utilization else max(item["array_size"]**2 for group in groups.values() for item in group)
    height = 219 + 67 * len(groups)
    x0, x1, y0, y1 = 214, 1020, 150, height - 69
    width = x1 - x0
    footer = ("Useful MACs ÷ (device-busy cycles × physical PEs)" if utilization else
              "Useful MACs per device-busy cycle. Peak is 16 for 4×4 and 64 for 8×8.")
    lines = _header(height, title, subtitle)
    lines.extend(_legend([(f"{size}×{size} array", color) for size, color in COLORS.items()], 121))
    for tick in range(5):
        x = x0 + width * tick / 4
        lines.append(_line(x, y0, x, y1))
        label = f"{maximum * tick / 4:g}" + ("%" if utilization else "")
        lines.append(_text(x, y1 + 23, label, size=13, color=MUTED, anchor="middle"))
    for group_index, ((name, shape), group) in enumerate(groups.items()):
        y = y0 + 67 * group_index + 14
        lines.append(_text(x0 - 17, y + 18, " × ".join(map(str, shape)), anchor="end", weight=700))
        if sum(other_shape == shape for _, other_shape in groups) > 1:
            lines.append(_text(x0 - 17, y + 38, name.removeprefix("bench_").replace("_", " "),
                               anchor="end", size=12, color=MUTED))
        for index, item in enumerate(sorted(group, key=lambda measurement: measurement["array_size"])):
            size = item["array_size"]
            value = item["derived_from_counters"][quantity] * scale
            bar_width = width * value / maximum
            bar_y = y + 21 * index
            lines.append(f'<rect x="{x0}" y="{bar_y}" width="{bar_width:.2f}" height="15" '
                         f'rx="3" fill="{COLORS.get(size, MUTED)}"/>')
            label = f"{value:.1f}%" if utilization else f"{value:.2f}"
            lines.append(_text(x0 + bar_width + 9, bar_y + 12, label, size=13, weight=700))
    lines.append(_text(46, height - 17, f"Shapes are M × N × K. {footer}", size=13, color=MUTED))
    return "\n".join([*lines, "</svg>", ""])


def _area_chart(report: dict) -> str | None:
    points = [entry for entry in report["post_route_estimates"]
              if entry.get("routed_cell_area_um2") and entry.get("estimated_peak_gops_at_post_route_fmax")]
    if not points:
        return None
    max_area = 1.15 * max(entry["routed_cell_area_um2"] for entry in points)
    max_gops = 1.15 * max(entry["estimated_peak_gops_at_post_route_fmax"] for entry in points)
    height = 600
    x0, x1, y0, y1 = 128, 947, 480, 155

    def plot(area: float, gops: float) -> tuple[float, float]:
        return x0 + (x1 - x0) * area / max_area, y0 + (y1 - y0) * gops / max_gops

    platform = report["physical_platform"] or "Technology library"
    corner = report["physical_corner"] or "timing"
    lines = _header(height, "Routed area and projected throughput",
                    f"{platform} {corner} corner · Static timing clock estimate × operations per cycle")
    lines.extend(_legend([("All PEs active", INK), ("8 × 8 × 8 RTL cycle count", "#7e8d87")], 123))
    for tick in range(6):
        fraction = tick / 5
        x, y = plot(max_area * fraction, max_gops * fraction)
        lines.extend((_line(x0, y, x1, y), _line(x, y0, x, y1)))
        lines.append(_text(x, y0 + 23, f"{max_area * fraction / 1000:.1f}", size=13, anchor="middle", color=MUTED))
        lines.append(_text(x0 - 13, y + 4, f"{max_gops * fraction:.0f}", size=13, anchor="end", color=MUTED))
    lines.append(_text((x0 + x1) / 2, 531, "Routed cell area (thousand µm²)", anchor="middle"))
    lines.append(f'<g transform="translate(52 318) rotate(-90)">'
                 f'{_text(0, 0, "Projected throughput (GOPS)", anchor="middle")}</g>')
    for entry in points:
        size = entry["array_size"]
        area = entry["routed_cell_area_um2"]
        gops = entry["estimated_peak_gops_at_post_route_fmax"]
        color = COLORS.get(size, INK)
        x, y = plot(area, gops)
        workload_gops = entry["estimated_8x8x8_gops_at_post_route_fmax"]
        if workload_gops is not None:
            _, workload_y = plot(area, workload_gops)
            lines.append(_line(x, y, x, workload_y, color))
            lines.append(f'<circle cx="{x:.2f}" cy="{workload_y:.2f}" r="5" fill="#f8fbfa" stroke="{color}" stroke-width="2"/>')
            lines.append(_text(x + 12, workload_y + 5, f"{workload_gops:.1f} GOPS", size=14, color=color))
        lines.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="7" fill="{color}"/>')
        lines.append(_text(x + 13, y + 5, f"{size}×{size} · {gops:.1f} GOPS", size=16, color=color, weight=700))
    lines.append(_text(46, 568, "Routed estimates use typical-corner STA and count two operations per MAC. See stream DRC in the results.",
                       size=13, color=MUTED))
    return "\n".join([*lines, "</svg>", ""])


def write_charts(report: dict, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    charts = {
        "throughput.svg": _bar_chart(report["measurements"], utilization=False),
        "utilization.svg": _bar_chart(report["measurements"], utilization=True),
        "area-performance.svg": _area_chart(report),
    }
    for filename, svg in charts.items():
        path = destination / filename
        if svg is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(svg, encoding="utf-8")
