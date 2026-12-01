"""Render the measured 4×4 Verilator VCD compute window as a standalone SVG."""

import argparse
from html import escape
from pathlib import Path

from software.reference import wrap_i32


SIGNALS = ("clk", "state", "busy", "done", "loading_step", "write_row", "cycles", "a_valid",
           "w_valid", "raw_column[0][0]", "raw_column[3][3]")


def trace(path: Path) -> list[tuple[int, dict[str, int]]]:
    """Return timestamped value changes for the DUT's top-level signals."""
    scope: list[str] = []
    by_code: dict[str, str] = {}
    events: list[tuple[int, dict[str, int]]] = []
    values: dict[str, int] = {}
    time = 0
    with path.open() as stream:
        for line in stream:
            fields = line.split()
            match fields:
                case ["$scope", _, name, "$end"]:
                    scope.append(name)
                case ["$upscope", "$end"]:
                    scope.pop()
                case ["$var", _, _, code, name, *_]:
                    if scope == ["TOP", "accelerator"] and name in SIGNALS:
                        by_code[code] = name
                case ["$enddefinitions", "$end"]:
                    break
        if set(by_code.values()) != set(SIGNALS):
            raise ValueError("VCD is missing waveform signals for the 4×4 configuration")

        for line in stream:
            item = line.strip()
            if item.startswith("#"):
                if len(values) == len(SIGNALS):
                    events.append((time, values.copy()))
                time = int(item[1:])
            elif item.startswith("b"):
                bits, code = item[1:].split()
                if code in by_code:
                    values[by_code[code]] = int(bits, 2)
            elif item.startswith(("0", "1")) and item[1:] in by_code:
                values[by_code[item[1:]]] = int(item[0])
        events.append((time, values))
    return events


def segments(values: list[str]) -> list[tuple[int, int, str]]:
    """Group consecutive sampled bus values into labelled intervals."""
    result = []
    begin = 0
    for end in range(1, len(values) + 1):
        if end == len(values) or values[end] != values[begin]:
            result.append((begin, end, values[begin]))
            begin = end
    return result


def generate(events: list[tuple[int, dict[str, int]]], output: Path) -> None:
    start = next(time for time, signals in events if signals["state"] == 1)
    end, finished = next((time, signals) for time, signals in events if signals["done"])
    clocks = finished["cycles"]
    period = (end - start) // clocks
    window_start = start - period
    window_end = end + 2 * period
    width, height, left = 1280, 520, 200
    plot_width = width - left - 32
    cell = plot_width / ((window_end - window_start) // period)

    def x(time: int) -> float:
        return left + (time - window_start) * cell / period

    # The input is a Verilator VCD with a monotonically increasing timebase.
    points = [(time, values) for time, values in events if window_start <= time <= window_end]
    ticks = range(window_start, window_end, period)
    samples = [next(values for time, values in points if time == tick) for tick in ticks]
    markup = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
        '<title>4×4 systolic array Verilator compute waveform</title>',
        '<desc>Recorded clock, scheduler states, lane inputs, PE accumulators, row writeback and done.</desc>',
        '<rect width="100%" height="100%" fill="#0b1420"/>',
        '<g font-family="DejaVu Sans, sans-serif">',
        '<text x="32" y="44" fill="#f0f6fa" font-size="25" font-weight="700">4×4 compute waveform</text>',
        '<text x="32" y="72" fill="#afc0cf" font-size="14">Verilator trace · 4×4×4 signed INT8 GEMM · '
        'cycle 0 begins at the accepted START edge</text>',
    ]

    for i, tick in enumerate(ticks):
        x0 = x(tick)
        markup.append(f'<path d="M{x0:.2f},104 V455" stroke="#2a4155" stroke-width="1"/>')
        markup.append(f'<text x="{x0 + cell/2:.2f}" y="112" text-anchor="middle" fill="#a9bfd0" '
                      f'font-size="11">{i - 1}</text>')
    markup.append(f'<path d="M{x(window_end):.2f},104 V455" stroke="#2a4155"/>')

    def label(name: str, y: int) -> None:
        markup.append(f'<text x="32" y="{y+5}" fill="#d5e4ee" font-size="15">{escape(name)}</text>')

    def bit(name: str, signal: str, y: int, color: str) -> None:
        label(name, y)
        current = points[0][1][signal]
        path = [f"M{x(window_start):.2f},{y + 8 - 16*current}"]
        for time, values in points[1:]:
            value = values[signal]
            if value != current:
                path.append(f"H{x(time):.2f} V{y + 8 - 16*value}")
            current = value
        path.append(f"H{x(window_end):.2f}")
        markup.append(f'<path d="{" ".join(path)}" stroke="{color}" stroke-width="2.1" fill="none"/>')

    def bus(name: str, values: list[str], y: int, palette: dict[str, str] | None = None) -> None:
        label(name, y)
        for first, after, value in segments(values):
            color = (palette or {}).get(value, "#28445a")
            size = min(13.0, (after - first) * cell / max(1, len(value)) * 1.45)
            x0 = left + first * cell
            used = (after - first) * cell
            markup.append(f'<rect x="{x0+2:.2f}" y="{y-14}" width="{used-4:.2f}" height="28" '
                          f'rx="4" fill="{color}"/>')
            markup.append(f'<text x="{x0+used/2:.2f}" y="{y+4}" text-anchor="middle" font-size="{size:.2f}" '
                          f'fill="#f0f6fa" font-family="DejaVu Sans Mono, monospace">{escape(value)}</text>')

    bits = [(values["a_valid"], values["w_valid"]) for values in samples]
    states = [
        {0: "IDLE", 1: "CLEAR", 2: "FEED" if values["loading_step"] else "DRAIN",
         3: "WRITE"}[values["state"]] for values in samples
    ]
    bit("Clock", "clk", 144, "#9bb1c3")
    bus("Scheduler", states, 185, {"IDLE": "#223242", "CLEAR": "#38617c", "FEED": "#20665d",
                                   "DRAIN": "#365d8e", "WRITE": "#6b5131"})
    bit("Busy", "busy", 227, "#53d2c1")
    bus("Input valid A / W", [f"{a:x} / {w:x}" for a, w in bits], 268)
    bus("PE (0,0) accumulator", [str(wrap_i32(v["raw_column[0][0]"])) for v in samples], 309)
    bus("PE (3,3) accumulator", [str(wrap_i32(v["raw_column[3][3]"])) for v in samples], 351)
    bus("Output row", [str(v["write_row"]) if v["state"] == 3 else "—" for v in samples], 393)
    bit("Done", "done", 435, "#ffc67d")
    markup.append('<text x="32" y="489" fill="#a9bfd0" font-size="14">'
                  f'Input masks are hexadecimal. Accumulators are signed decimal. Busy spans {clocks} clocks.'
                  '</text></g></svg>')
    output.write_text("\n".join(markup) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vcd", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    generate(trace(args.vcd), args.svg)


if __name__ == "__main__":
    main()
