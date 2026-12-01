#!/usr/bin/env python3
"""Read the merged stream with KLayout and verify the accelerator top cell."""

import argparse
import json
from pathlib import Path

import klayout.db as db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()

    layout = db.Layout()
    layout.read(str(args.path))
    tops = layout.top_cells()
    if len(tops) != 1 or tops[0].name != "accelerator":
        parser.error(f"expected only the accelerator top cell, got {[cell.name for cell in tops]}")

    top = tops[0]
    bounds = top.bbox()
    if bounds.empty() or top.child_cells() == 0:
        parser.error("the accelerator top cell has no placed geometry")

    print(json.dumps({
        "file": args.path.name,
        "top_cell": top.name,
        "layers": layout.layers(),
        "cells": layout.cells(),
        "direct_child_cell_types": top.child_cells(),
        "instance_records": sum(1 for _ in top.each_inst()),
        "geometry_width_um": round(bounds.width() * layout.dbu, 6),
        "geometry_height_um": round(bounds.height() * layout.dbu, 6),
    }, indent=2))


if __name__ == "__main__":
    main()
