#!/usr/bin/env python3
"""Render the static architecture figures as standalone SVGs."""
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
INK = "#e5f0f7"
MUTED = "#a1b8c9"
BG = "#0a1724"
PANEL = "#10283a"
LINE = "#35526a"
TEAL = "#57d9c3"
BLUE = "#80b7ff"
AMBER = "#ffcd80"
LILAC = "#c6a8ff"


class Figure:
    def __init__(self, w, h, title, subtitle):
        self.parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
                      'role="img" aria-labelledby="title description">',
                      f'<title id="title">{escape(title)}</title>',
                      f'<desc id="description">{escape(subtitle)}</desc>',
                      '<defs><marker id="tip" viewBox="0 0 7 7" refX="6.5" refY="3.5" '
                      'markerWidth="7" markerHeight="7" orient="auto">'
                      '<path d="M0 0L7 3.5L0 7Z" fill="context-stroke"/></marker></defs>',
                      f'<rect width="{w}" height="{h}" rx="20" fill="{BG}"/>']
        self.text(37, 45, title, 27, weight=700)
        self.text(38, 73, subtitle, 15, MUTED)
        self.parts.append(f'<path d="M38 89H{w-38}" stroke="{LINE}"/>')

    def text(self, x, y, value, size=15, fill=INK, *, anchor="start", weight=400):
        self.parts.append(
            f'<text x="{x}" y="{y}" fill="{fill}" font-family="DejaVu Sans, sans-serif" '
            f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'
        )

    def box(self, x, y, w, h, fill=PANEL, stroke=LINE, radius=9):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
                          f'fill="{fill}" stroke="{stroke}"/>')

    def arrow(self, points, color, *, end=True, dashed=False):
        coords = " ".join(f"{x},{y}" for x, y in points)
        marker = ' marker-end="url(#tip)"' if end else ""
        dash = ' stroke-dasharray="5 5"' if dashed else ""
        self.parts.append(f'<polyline points="{coords}" fill="none" stroke="{color}" '
                          f'stroke-width="2" stroke-linejoin="round"{marker}{dash}/>')

    def block(self, x, y, w, h, title, detail, color):
        self.box(x, y, w, h, stroke=color)
        self.text(x + 13, y + 26, title, 16, color, weight=700)
        self.text(x + 13, y + 47, detail, 13, MUTED)

    def write(self, name):
        (ASSETS / name).write_text("\n".join(self.parts + ["</svg>", ""]), encoding="utf-8")


def architecture():
    fig = Figure(1040, 525, "INT8 systolic accelerator architecture",
                 "4×4 or 8×8 mesh · signed INT8 operands · INT32 accumulation")
    fig.block(40, 132, 218, 69, "Word-mapped host", "Ready/valid + 32-bit words", BLUE)
    fig.block(333, 132, 285, 69, "Control and scheduling", "Mapped access, tile FSM, counters", BLUE)
    fig.block(716, 132, 282, 69, "Bias banks", "One INT32 word per column", LILAC)
    fig.block(40, 242, 218, 67, "Activation banks", "One INT8 per active bank", TEAL)
    fig.block(40, 345, 218, 67, "Weight banks", "One INT8 per active bank", AMBER)
    fig.block(333, 270, 285, 122, "Systolic mesh", "Skew registers + 16 or 64 PEs", TEAL)
    fig.text(347, 354, "One K slice per injection clock", 14, MUTED)
    fig.text(347, 375, "INT32 partial sums stay in each PE", 14, MUTED)
    fig.block(716, 270, 282, 71, "Column postprocessing", "Bias → ReLU → requantize", LILAC)
    fig.block(716, 393, 282, 71, "Result banks", "One output row written per cycle", LILAC)
    fig.arrow([(258, 166), (333, 166)], BLUE)
    fig.arrow([(333, 185), (258, 185)], BLUE)
    fig.arrow([(476, 201), (476, 270)], BLUE, dashed=True)
    fig.arrow([(258, 274), (288, 274), (288, 303), (333, 303)], TEAL)
    fig.arrow([(258, 376), (288, 376), (288, 356), (333, 356)], AMBER)
    fig.arrow([(618, 305), (716, 305)], LILAC)
    fig.arrow([(856, 201), (856, 270)], LILAC)
    fig.arrow([(856, 341), (856, 393)], LILAC)
    fig.arrow([(365, 201), (365, 218), (24, 218), (24, 376), (40, 376)], BLUE)
    fig.arrow([(24, 274), (40, 274)], BLUE)
    fig.arrow([(618, 165), (716, 165)], BLUE)
    fig.arrow([(998, 428), (1016, 428), (1016, 108), (560, 108), (560, 132)], BLUE)
    fig.text(712, 104, "Result readback after DONE", 13, BLUE)
    fig.text(40, 494, "Solid blue paths carry host reads and writes through the controller.", 13, BLUE)
    fig.text(40, 512, "The dashed path marks mesh clear and step control.", 13, BLUE)
    fig.write("architecture.svg")


def pe():
    fig = Figure(880, 430, "Processing element",
                 "Operands follow registered links. The partial sum remains local.")
    fig.block(38, 126, 216, 65, "A input from west", "Signed INT8 + valid", TEAL)
    fig.block(38, 236, 216, 65, "W input from north", "Signed INT8 + valid", AMBER)
    fig.block(319, 174, 202, 68, "8 × 8 multiplier", "Signed 16-bit product", TEAL)
    fig.block(319, 292, 202, 68, "Add and wrap", "INT32 accumulation", LILAC)
    fig.block(613, 126, 228, 65, "A register → east", "Capture on step + A valid", TEAL)
    fig.block(613, 218, 228, 65, "W register → south", "Capture on step + W valid", AMBER)
    fig.block(613, 310, 228, 65, "INT32 accumulator", "Capture on step + both valid", LILAC)
    fig.arrow([(254, 158), (283, 158), (283, 188), (319, 188)], TEAL)
    fig.arrow([(254, 269), (284, 269), (284, 226), (319, 226)], AMBER)
    fig.arrow([(283, 158), (283, 108), (589, 108), (589, 158), (613, 158)], TEAL)
    fig.arrow([(284, 269), (284, 263), (590, 263), (590, 249), (613, 249)], AMBER)
    fig.arrow([(420, 242), (420, 292)], TEAL)
    fig.arrow([(521, 330), (613, 330)], LILAC)
    fig.arrow([(613, 354), (578, 354), (578, 386), (407, 386), (407, 360)], LILAC)
    fig.text(39, 408, "Tile clear and reset clear the partial sum and link state", 14, MUTED)
    fig.write("pe.svg")


def systolic(side):
    compact = side == 8
    x_start, dx, dy = (232, 106, 72) if compact else (338, 139, 82)
    cell_width, cell_height = 74, 50
    footer = 181 + (side - 1) * dy + cell_height + 50
    fig = Figure(1090 if compact else 920, footer + 48, f"Operand wavefront in a {side}×{side} mesh",
                 "Each cell shows the FEED step when its first product (k = 0) is accumulated.")
    for col in range(side):
        x = x_start + dx * col + cell_width // 2
        fig.text(x, 124, f"W column {col}", 13, AMBER, anchor="middle")
        fig.text(x, 146, f"skew {col}", 12, MUTED, anchor="middle")
        fig.arrow([(x, 154), (x, 181)], AMBER)
    for row in range(side):
        y = 181 + dy * row
        fig.text(40, y + 23, f"A row {row}", 14, TEAL, weight=700)
        fig.text(126, y + 23, f"skew {row}", 13, MUTED)
        fig.arrow([(192, y + 25), (x_start, y + 25)], TEAL)
        for col in range(side):
            x = x_start + dx * col
            center = x + cell_width // 2
            fig.box(x, y, cell_width, cell_height, stroke="#617d98")
            fig.text(center, y + 22, f"PE {row},{col}", 12, INK, anchor="middle")
            fig.text(center, y + 39, f"step {row + col}", 12, LILAC, anchor="middle")
            if row < side - 1:
                fig.arrow([(center, y + cell_height), (center, y + dy)], AMBER)
            if col < side - 1:
                fig.arrow([(x + cell_width, y + 25), (x + dx, y + 25)], TEAL)
    fig.text(40, footer, "For any sample k, matching operands meet at step k + row + column.", 15)
    fig.text(40, footer + 23, f"The far corner sees the last pair at step K − 1 + {2 * (side - 1)}.", 14, MUTED)
    fig.write("systolic-8x8.svg" if compact else "systolic.svg")


def schedule():
    fig = Figure(1050, 442, "Single-tile cycle schedule",
                 "4×4 array, K = 4 · interval starts on the cycle after START is accepted")
    start_x, step_x = 207, 52
    y = 124
    phases = [(0, 1, "Clear", BLUE), (1, 4, "Inject 4 slices", TEAL),
              (5, 6, "Drain 6 steps", AMBER), (11, 4, "Write 4 rows", LILAC)]
    for first, length, label, color in phases:
        x = start_x + step_x * first
        fig.box(x + 2, y, step_x * length - 4, 30, fill=color, stroke=color, radius=5)
        fig.text(x + step_x*length/2, y + 20, label, 12, BG, anchor="middle", weight=700)
    for clock in range(15):
        fig.text(start_x + step_x * clock + 26, 179, clock, 13, MUTED, anchor="middle")
    rows = [("A / W injection", 1, ["k0", "k1", "k2", "k3"], TEAL),
            ("PE (0,0) MAC", 1, ["k0", "k1", "k2", "k3"], TEAL),
            ("PE (1,2) MAC", 4, ["k0", "k1", "k2", "k3"], AMBER),
            ("PE (3,3) MAC", 7, ["k0", "k1", "k2", "k3"], AMBER),
            ("Result bank write", 11, ["r0", "r1", "r2", "r3"], LILAC)]
    for i, (label, first, values, color) in enumerate(rows):
        y = 197 + i*39
        fig.text(40, y + 20, label, 15)
        for clock in range(15):
            x = start_x + clock*step_x
            active = first <= clock < first + len(values)
            fig.box(x + 2, y, step_x - 4, 30, stroke=color if active else LINE, radius=4)
            if active:
                fig.text(x + 26, y + 20, values[clock-first], 12, color, anchor="middle")
    fig.text(40, 418, "15 busy cycles   =   1 clear   +   4 injection   +   6 drain   +   4 writeback", 15, MUTED)
    fig.write("schedule.svg")


def memory():
    fig = Figure(1020, 439, "Scratchpad memory hierarchy",
                 "Reference geometry D = 8, S = 4 · four banks in each scratchpad")
    entries = [
        ("Activation A", "64 × INT8", "row mod S", "⌊row/S⌋ × D + k", TEAL),
        ("Weight W", "64 × INT8", "col mod S", "⌊col/S⌋ × D + k", AMBER),
        ("Bias", "8 × INT32", "col mod S", "⌊col/S⌋", LILAC),
        ("Result C", "64 × INT32", "col mod S", "row × (D/S) + ⌊col/S⌋", BLUE),
    ]
    for x, label in ((55, "Scratchpad"), (249, "Capacity"), (435, "Bank"), (621, "Address in bank")):
        fig.text(x, 127, label, 14, MUTED, weight=700)
    for i, (name, capacity, bank, address, color) in enumerate(entries):
        y = 146 + i*50
        fig.box(39, y, 941, 43)
        fig.text(55, y + 27, name, 15, color, weight=700)
        fig.text(249, y + 27, capacity)
        fig.text(435, y + 27, bank)
        fig.text(621, y + 27, address)
    fig.arrow([(40, 372), (980, 372)], LINE, end=False)
    fig.text(40, 402, "Per tile: parallel A / W bank reads → 16 PE-local sums → column-parallel writeback", 15)
    fig.write("memory.svg")


def implementation_flow():
    fig = Figure(1120, 400, "ASIC physical design checkpoints",
                 "Nangate45 · 4×4 and 8×8 variants · MAX_DIM = 8 · 5 ns target")
    blocks = [
        (40, "Technology mapping", "Yosys / ABC cell netlist", BLUE),
        (305, "Floorplan and placement", "Power grid and legal cells", BLUE),
        (570, "Clock tree synthesis", "Clock buffers and timing repair", TEAL),
        (835, "Global routing", "5_1_grt.odb + SDC", TEAL),
    ]
    for x, name, detail, color in blocks:
        fig.block(x, 118, 245, 70, name, detail, color)
    for x in (285, 550, 815):
        fig.arrow([(x, 153), (x + 20, 153)], TEAL)

    fig.block(835, 245, 245, 70, "Detailed routing", "5_2_route.odb + router markers", AMBER)
    fig.block(570, 245, 245, 70, "Extraction and STA", "Final SPEF, slack and area", LILAC)
    fig.block(305, 245, 245, 70, "GDSII stream", "Merged geometry and hierarchy", LILAC)
    fig.block(40, 245, 245, 70, "Independent stream DRC", "FreePDK45 rule-deck markers", LILAC)
    fig.arrow([(957, 188), (957, 245)], AMBER)
    for x in (835, 570, 305):
        fig.arrow([(x, 280), (x - 20, 280)], LILAC)

    fig.text(40, 354, "The RTL oracle verifies behavior. Netlist equivalence checks logic preservation after physical optimization.", 14)
    fig.text(40, 379, "Router marks, stream rule-deck marks and static timing each describe a different check.", 14, MUTED)
    fig.write("implementation-flow.svg")


def main():
    ASSETS.mkdir(exist_ok=True)
    for generate in (architecture, pe, schedule, memory, implementation_flow):
        generate()
    for side in (4, 8):
        systolic(side)


if __name__ == "__main__":
    main()
