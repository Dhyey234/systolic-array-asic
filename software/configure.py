"""Emit row-major matrix fixtures and memory-mapped host transactions."""

import argparse
import json
from dataclasses import dataclass
from operator import index
from pathlib import Path
from random import Random

from software.reference import I32_MAX, I32_MIN, I8_MAX, I8_MIN, matmul, matrix_shape


CSR = {
    "command": 0x00,
    "status": 0x04,
    "m": 0x08,
    "n": 0x0C,
    "k": 0x10,
    "flags": 0x14,
    "multiplier": 0x18,
    "shift": 0x1C,
    "capabilities": 0x20,
    "cycles": 0x24,
    "macs": 0x28,
    "act_reads": 0x2C,
    "weight_reads": 0x30,
    "output_writes": 0x34,
    "tiles": 0x38,
    "feed_cycles": 0x3C,
}

ACTIVATIONS = 0x1000
WEIGHTS = 0x2000
BIAS = 0x3000
OUTPUT = 0x4000


@dataclass(frozen=True)
class Problem:
    a: list[list[int]]
    b: list[list[int]]
    bias: list[int] | None = None
    relu: bool = False
    requantize: bool = False
    multiplier: int = 1
    shift: int = 0

    @property
    def flags(self) -> int:
        return int(self.bias is not None) | (int(self.relu) << 1) | (int(self.requantize) << 2)


def _supported_max_dim(value: int) -> bool:
    return 2 <= value <= 32 and value & (value - 1) == 0


def configuration(problem: Problem, max_dim: int) -> dict:
    """Create a self-contained fixture with software expectations and bus transactions."""
    m, k = matrix_shape(problem.a, "A")
    b_rows, n = matrix_shape(problem.b, "B")
    if k != b_rows:
        raise ValueError("A's column count must equal B's row count")
    if not _supported_max_dim(max_dim) or max(m, n, k) > max_dim:
        raise ValueError("MAX_DIM must be a power of two in [2, 32] and at least M, N and K")
    multiplier, shift = index(problem.multiplier), index(problem.shift)
    if not I32_MIN <= multiplier <= I32_MAX or not 0 <= shift <= 31:
        raise ValueError("multiplier must fit INT32 and shift must be between 0 and 31")
    expected = matmul(problem.a, problem.b, problem.bias, relu=problem.relu,
                      requantize=problem.requantize, multiplier=multiplier, shift=shift)

    def write(address: int, value: int) -> dict:
        return {"op": "write", "address": address, "data": value & 0xFFFFFFFF}

    transactions = [{"op": "read", "address": CSR["capabilities"], "mask": 0xFF00,
                     "expect": max_dim << 8}]
    transactions.extend(write(CSR[name], value) for name, value in (
        ("m", m), ("n", n), ("k", k), ("flags", problem.flags),
        ("multiplier", multiplier), ("shift", shift),
    ))
    for base, matrix in ((ACTIVATIONS, problem.a), (WEIGHTS, problem.b)):
        transactions.extend(write(base + 4 * (row * max_dim + column), value & 0xFF)
                            for row, values in enumerate(matrix) for column, value in enumerate(values))
    if problem.bias is not None:
        transactions.extend(write(BIAS + 4 * column, value) for column, value in enumerate(problem.bias))
    transactions.append(write(CSR["command"], 1))
    transactions.append({"op": "poll", "address": CSR["status"], "mask": 3, "expect": 2})
    transactions.extend({"op": "read", "address": OUTPUT + 4 * (row * max_dim + column),
                         "mask": 0xFFFFFFFF, "expect": value & 0xFFFFFFFF}
                        for row, values in enumerate(expected) for column, value in enumerate(values))
    transactions.extend({"op": "read", "address": CSR[name], "capture": name}
                        for name in ("cycles", "macs", "act_reads", "weight_reads", "output_writes", "tiles", "feed_cycles"))
    return {
        "schema_version": 1,
        "expected_execution": "software_reference",
        "shape_mnk": [m, n, k],
        "max_dim": max_dim,
        "activations": problem.a,
        "weights": problem.b,
        "bias": problem.bias,
        "relu": problem.relu,
        "requantize": problem.requantize,
        "multiplier": multiplier,
        "shift": shift,
        "flags": problem.flags,
        "expected_output": expected,
        "transactions": transactions,
    }


def verilator_vector(fixture: dict, name: str = "fixture") -> str:
    """Encode one fixture for the C++ integration driver."""
    if not name or any(character.isspace() for character in name):
        raise ValueError("fixture name must be one token")
    m, n, k = fixture["shape_mnk"]
    header = [name, m, n, k, fixture["flags"], fixture["multiplier"], fixture["shift"], 0, 0]
    matrices = (fixture["activations"], fixture["weights"], [fixture["bias"] or [0] * n],
                fixture["expected_output"])
    lines = [" ".join(map(str, header))]
    lines.extend(" ".join(str(value) for row in matrix for value in row) for matrix in matrices)
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", nargs=3, type=int, metavar=("M", "N", "K"), default=(4, 4, 4))
    parser.add_argument("--max-dim", type=int, default=8)
    parser.add_argument("--seed", type=lambda value: int(value, 0), default=0x087C)
    parser.add_argument("--bias", action="store_true")
    parser.add_argument("--relu", action="store_true")
    parser.add_argument("--requantize", action="store_true")
    parser.add_argument("--multiplier", type=int, default=1)
    parser.add_argument("--shift", type=int, default=0)
    parser.add_argument("--format", choices=("json", "verilator"), default="json")
    parser.add_argument("--name", default="fixture", help="operation name for the Verilator format")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    m, n, k = args.shape
    if not _supported_max_dim(args.max_dim) or not 1 <= min(m, n, k) <= max(m, n, k) <= args.max_dim:
        parser.error("MAX_DIM must be a power of two in [2, 32] and at least M, N and K")
    rng = Random(args.seed)
    a = [[rng.randint(I8_MIN, I8_MAX) for _ in range(k)] for _ in range(m)]
    b = [[rng.randint(I8_MIN, I8_MAX) for _ in range(n)] for _ in range(k)]
    bias = [rng.randint(-10000, 10000) for _ in range(n)] if args.bias else None
    try:
        fixture = configuration(Problem(a, b, bias, args.relu, args.requantize,
                                        args.multiplier, args.shift), args.max_dim)
        fixture["seed"] = args.seed
        serialized = (verilator_vector(fixture, args.name) if args.format == "verilator"
                      else json.dumps(fixture, indent=2) + "\n")
    except ValueError as error:
        parser.error(str(error))
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
