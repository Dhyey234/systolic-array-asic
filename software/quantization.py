"""Symmetric signed INT8 quantization and hardware scale approximation."""

from collections.abc import Sequence
from math import ceil, floor, isfinite, sqrt, ulp

from software.reference import I8_MAX, I8_MIN, I32_MAX, I32_MIN, matrix_shape


def round_away(value: float) -> int:
    """Round to nearest with ties away from zero."""
    if not isfinite(value):
        raise ValueError("quantization requires finite values")
    # Subtract the integer part first to avoid changing a value just below 0.5.
    integer = floor(value) if value >= 0 else ceil(value)
    fraction = value - integer
    return integer + (fraction >= 0.5) - (fraction <= -0.5)


def symmetric_scale(values: Sequence[Sequence[float]]) -> float:
    """Choose a zero-point-zero scale that maps peak magnitude to 127."""
    matrix_shape(values, "values")
    magnitudes = [abs(value) for row in values for value in row]
    if not all(isfinite(value) for value in magnitudes):
        raise ValueError("quantization requires finite values")
    peak = max(magnitudes)
    return max(peak / I8_MAX, ulp(0.0)) if peak else 1.0


def quantize_i8(values: Sequence[Sequence[float]], scale: float) -> list[list[int]]:
    """Quantize a matrix using zero point 0 and the full signed INT8 range."""
    if not isfinite(scale) or scale <= 0:
        raise ValueError("INT8 scale must be finite and positive")
    matrix_shape(values, "values")

    def quantize(value: float) -> int:
        if not isfinite(value):
            raise ValueError("quantization requires finite values")
        return round_away(min(I8_MAX, max(I8_MIN, value / scale)))

    return [[quantize(value) for value in row] for row in values]


def quantize_bias(values: Sequence[float], activation_scale: float, weight_scale: float) -> list[int]:
    """Encode floating-point bias in INT32 accumulator units."""
    if not all(isfinite(scale) and scale > 0 for scale in (activation_scale, weight_scale)):
        raise ValueError("activation and weight scales must be finite and positive")
    scale = activation_scale * weight_scale
    if not isfinite(scale) or scale == 0:
        raise ValueError("accumulator scale is outside the floating-point range")
    bias = [round_away(value / scale) for value in values]
    if any(not I32_MIN <= value <= I32_MAX for value in bias):
        raise OverflowError("bias does not fit INT32 accumulator units")
    return bias


def fixed_scale(scale: float) -> tuple[int, int]:
    """Approximate a real scale by M / 2**S for signed INT32 M and 0 ≤ S ≤ 31."""
    if not isfinite(scale) or not I32_MIN <= scale <= I32_MAX:
        raise ValueError("scale is outside the supported signed multiplier range")
    for shift in range(31, -1, -1):
        multiplier = round_away(scale * (1 << shift))
        if I32_MIN <= multiplier <= I32_MAX:
            return multiplier, shift
    raise AssertionError("no encoding even at shift 0")


def dequantize(values: Sequence[Sequence[int]], scale: float) -> list[list[float]]:
    if not isfinite(scale) or scale <= 0:
        raise ValueError("dequantization scale must be finite and positive")
    return [[value * scale for value in row] for row in values]


def error_metrics(expected: Sequence[Sequence[float]], actual: Sequence[Sequence[float]]) -> dict:
    """Measure absolute and RMS error between equal, nonempty matrix shapes."""
    if matrix_shape(expected, "expected") != matrix_shape(actual, "actual"):
        raise ValueError("error analysis requires equal matrix shapes")
    errors = [abs(left - right) for e_row, a_row in zip(expected, actual)
              for left, right in zip(e_row, a_row)]
    count = len(errors)
    return {
        "elements": count,
        "max_absolute_error": max(errors),
        "mean_absolute_error": sum(errors) / count,
        "root_mean_square_error": sqrt(sum(error**2 for error in errors) / count),
    }
