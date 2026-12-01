"""Independent scalar oracle for the INT8 accelerator arithmetic."""

from collections.abc import Sequence
from operator import index


I8_MIN, I8_MAX = -128, 127
I32_MIN, I32_MAX = -(1 << 31), (1 << 31) - 1
Matrix = Sequence[Sequence[int]]


def _in_range(value: int, lower: int, upper: int, name: str) -> int:
    value = index(value)
    if not lower <= value <= upper:
        raise ValueError(f"{name}={value} is outside [{lower}, {upper}]")
    return value


def wrap_i32(value: int) -> int:
    """Interpret the low 32 bits as a two's-complement signed integer."""
    return ((index(value) - I32_MIN) & ((1 << 32) - 1)) + I32_MIN


def mac_i32(acc: int, a: int, b: int) -> int:
    """Compute one signed 8-bit multiplication and wrapped 32-bit addition."""
    a = _in_range(a, I8_MIN, I8_MAX, "activation")
    b = _in_range(b, I8_MIN, I8_MAX, "weight")
    return wrap_i32(index(acc) + a * b)


def requantize_i8(value: int, multiplier: int, shift: int) -> int:
    """Scale with a signed multiplier, round ties away from zero, and clamp."""
    value = _in_range(value, I32_MIN, I32_MAX, "value")
    multiplier = _in_range(multiplier, I32_MIN, I32_MAX, "multiplier")
    shift = _in_range(shift, 0, 31, "shift")
    product = value * multiplier
    quotient, remainder = divmod(abs(product), 1 << shift)
    if 2 * remainder >= (1 << shift):
        quotient += 1
    rounded = -quotient if product < 0 else quotient
    return max(I8_MIN, min(I8_MAX, rounded))


def postprocess(
    acc: int,
    bias: int = 0,
    *,
    relu: bool = False,
    requantize: bool = False,
    multiplier: int = 1,
    shift: int = 0,
) -> int:
    """Apply INT32 bias, optional ReLU, and optional signed INT8 requantization."""
    bias = _in_range(bias, I32_MIN, I32_MAX, "bias")
    value = wrap_i32(index(acc) + bias)
    if relu:
        value = max(0, value)
    if requantize:
        value = requantize_i8(value, multiplier, shift)
    return value


def matrix_shape(matrix: Sequence[Sequence[int | float]], name: str) -> tuple[int, int]:
    """Validate a nonempty rectangular matrix and return (rows, columns)."""
    rows = len(matrix)
    if not rows or not len(matrix[0]):
        raise ValueError(f"{name} must contain at least one row and column")
    columns = len(matrix[0])
    if any(len(row) != columns for row in matrix):
        raise ValueError(f"{name} rows must have equal lengths")
    return rows, columns


def matmul(
    a: Matrix,
    b: Matrix,
    bias: Sequence[int] | None = None,
    *,
    relu: bool = False,
    requantize: bool = False,
    multiplier: int = 1,
    shift: int = 0,
) -> list[list[int]]:
    """Return row-major A[M,K] × B[K,N], with an optional bias per output column."""
    _, inner = matrix_shape(a, "A")
    b_rows, columns = matrix_shape(b, "B")
    if inner != b_rows:
        raise ValueError("A's column count must equal B's row count")
    if bias is None:
        bias = [0] * columns
    if len(bias) != columns:
        raise ValueError("bias must have one signed INT32 element per output column")

    b_columns = list(zip(*b))
    result = []
    for a_row in a:
        result_row = []
        for col, b_col in enumerate(b_columns):
            acc = 0
            for left, right in zip(a_row, b_col):
                acc = mac_i32(acc, left, right)
            result_row.append(postprocess(
                acc, bias[col], relu=relu, requantize=requantize,
                multiplier=multiplier, shift=shift,
            ))
        result.append(result_row)
    return result
