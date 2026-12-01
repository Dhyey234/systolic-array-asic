"""Generate deterministic stimuli and expected values for the RTL tests."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import random

from software.reference import mac_i32, matmul, postprocess
from software.workload import workload


@dataclass
class Operation:
    name: str
    a: list[list[int]]
    w: list[list[int]]
    bias: list[int] | None = None
    relu: bool = False
    requantize: bool = False
    multiplier: int = 1
    shift: int = 0
    stalls: bool = False
    reuse_output: bool = False

    @property
    def shape(self) -> tuple[int, int, int]:
        return len(self.a), len(self.w[0]), len(self.w)

    @property
    def flags(self) -> int:
        return int(self.bias is not None) | (int(self.relu) << 1) | (int(self.requantize) << 2)

    def expected(self) -> list[list[int]]:
        return matmul(
            self.a,
            self.w,
            self.bias,
            relu=self.relu,
            requantize=self.requantize,
            multiplier=self.multiplier,
            shift=self.shift,
        )


def matrix(rng: random.Random, rows: int, cols: int) -> list[list[int]]:
    return [[rng.randint(-128, 127) for _ in range(cols)] for _ in range(rows)]


def operations(array: int, max_dim: int, seed: int, count: int) -> list[Operation]:
    rng = random.Random(seed)
    result = [
        Operation("signed_limits", [[-128, 127]], [[-128, 127], [127, -128]]),
        Operation("wrap_positive", [[-128]], [[-128]], [(1 << 31) - 1]),
        Operation("wrap_negative", [[-128]], [[127]], [-(1 << 31)]),
        Operation("relu_after_wrap", [[-128]], [[-128]], [(1 << 31) - 1], relu=True),
        Operation("round_ties_away", [[1], [-1]], [[3, 1, -1, -3]], requantize=True, shift=1),
        Operation("saturate_int8", [[-128], [127]], [[-128, 127]], requantize=True),
        Operation(
            "negative_multiplier", [[1], [-1]], [[1, -1, 127, -128]],
            requantize=True, multiplier=-(1 << 31), shift=31,
        ),
        Operation("zero_result", [[0]], [[0]], [0], relu=True, requantize=True, stalls=True),
    ]

    benchmark_shapes = [(1, 1, 1), (4, 4, 4), (4, 4, 8), (8, 8, 8), (7, 5, 8),
                        (8, 8, 16), (15, 13, 16)]
    for m, n, k in benchmark_shapes:
        if max(m, n, k) <= max_dim:
            result.append(Operation(f"bench_{m}x{n}x{k}", matrix(rng, m, k), matrix(rng, k, n)))

    edge = min(array + 1, max_dim)
    for name, (m, n, k) in (
        ("tail_row", (edge, array, 1)),
        ("tail_column", (array, edge, 1)),
        ("tail_both", (edge, edge, max_dim)),
        ("full_memory", (max_dim, max_dim, max_dim)),
    ):
        result.append(Operation(name, matrix(rng, m, k), matrix(rng, k, n), stalls=True))

    for case in range(count):
        m, n, k = (rng.randint(1, max_dim) for _ in range(3))
        bias = [rng.randint(-(1 << 31), (1 << 31) - 1) for _ in range(n)]
        result.append(Operation(
            f"random_{case:03d}", matrix(rng, m, k), matrix(rng, k, n),
            bias if case & 1 else None, relu=bool(case & 2), requantize=bool(case & 4),
            multiplier=rng.choice([-65537, -1, 0, 1, 127, 65537, (1 << 31) - 1]),
            shift=rng.randint(0, 31), stalls=True,
        ))

    demo = workload()
    activations = demo.inputs
    for index, layer in enumerate(demo.layers, start=1):
        operation = Operation(
            f"nn_layer_{index}", activations, layer.weights, layer.bias, layer.relu,
            layer.requantize, layer.multiplier, layer.shift, reuse_output=index > 1,
        )
        if max(operation.shape) > max_dim:
            if index > 1:
                result.pop()
            break
        result.append(operation)
        activations = operation.expected()
    return result


def integration_vectors(path: Path, cases: list[Operation]) -> dict[str, dict[str, int]]:
    coverage: dict[str, Counter[str]] = {
        name: Counter() for name in ("flags", "shift", "multiplier_sign", "stress_mode")
    }
    with path.open("w") as out:
        for case in cases:
            m, n, k = case.shape
            print(case.name, m, n, k, case.flags, case.multiplier, case.shift, int(case.stalls),
                  int(case.reuse_output), file=out)
            for values in (case.a, case.w, [case.bias or [0] * n], case.expected()):
                print(*(value for row in values for value in row), file=out)
            coverage["flags"][str(case.flags)] += 1
            if case.requantize:
                coverage["shift"][str(case.shift)] += 1
                sign = (case.multiplier > 0) - (case.multiplier < 0)
                coverage["multiplier_sign"][str(sign)] += 1
            coverage["stress_mode"][str(case.stalls).lower()] += 1
    return {name: dict(bins) for name, bins in coverage.items()}


def unit_vectors(directory: Path, array: int, seed: int) -> None:
    rng = random.Random(seed)
    with (directory / "pe.txt").open("w") as out:
        acc = 0
        for _ in range(128):
            a, w = rng.randint(-128, 127), rng.randint(-128, 127)
            a_valid, w_valid, step = (rng.getrandbits(1) for _ in range(3))
            if a_valid and w_valid and step:
                acc = mac_i32(acc, a, w)
            print(a, w, a_valid, w_valid, step, acc, file=out)
        acc = 0
        # Each MAC adds 2**14. The final sample crosses the signed INT32 boundary.
        for _ in range(1 << 17):
            acc = mac_i32(acc, -128, -128)
        print(acc, file=out)

    extrema = [-(1 << 31), -(1 << 31) + 1, -129, -128, -3, -1, 0, 1, 3, 127, 128,
               (1 << 31) - 1]
    with (directory / "postprocess.txt").open("w") as out:
        for i in range(2048):
            acc = rng.choice(extrema) if i & 1 else rng.randint(-(1 << 31), (1 << 31) - 1)
            bias = rng.choice(extrema)
            multiplier = rng.choice(extrema)
            shift = rng.choice([0, 1, 2, 7, 15, 30, 31]) if i & 1 else rng.randint(0, 31)
            bias_on, relu, requant = bool(i & 1), bool(i & 2), bool(i & 4)
            expected = postprocess(
                acc, bias if bias_on else 0, relu=relu, requantize=requant,
                multiplier=multiplier, shift=shift,
            )
            print(acc, bias, int(bias_on), int(relu), int(requant), multiplier, shift,
                  expected, file=out)

    with (directory / "array.txt").open("w") as out:
        for k in (1, max(1, array - 1), array, array + 1):
            act, weight = matrix(rng, array, k), matrix(rng, k, array)
            print(k, file=out)
            for values in (act, weight):
                print(*(value for row in values for value in row), file=out)
            accumulated = [[0] * array for _ in range(array)]
            for cycle in range(k + 2 * (array - 1)):
                for row in range(array):
                    for col in range(array):
                        inner = cycle - row - col
                        if 0 <= inner < k:
                            accumulated[row][col] = mac_i32(
                                accumulated[row][col], act[row][inner], weight[inner][col],
                            )
                print(*(value for row in accumulated for value in row), file=out)
            assert accumulated == matmul(act, weight)
