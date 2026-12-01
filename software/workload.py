"""Deterministic two-layer quantized classifier for noisy 2×4 patterns."""

import json
from dataclasses import dataclass
from random import Random

from software.quantization import dequantize, error_metrics, fixed_scale, quantize_bias, quantize_i8, symmetric_scale
from software.reference import Matrix, matmul


LABELS = ("vertical", "horizontal", "descending", "ascending")
SEED = 0x42AC
PATTERNS = (
    (0, 4), (3, 7),
    (0, 1, 2, 3), (4, 5, 6, 7),
    (0, 5), (2, 7),
    (1, 4), (3, 6),
)


@dataclass(frozen=True)
class DenseLayer:
    weights: list[list[int]]
    bias: list[int]
    relu: bool
    multiplier: int
    shift: int
    output_scale: float
    requantize: bool = True

    def run(self, values: Matrix) -> list[list[int]]:
        return matmul(values, self.weights, self.bias, relu=self.relu,
                      requantize=self.requantize, multiplier=self.multiplier, shift=self.shift)


@dataclass(frozen=True)
class Workload:
    inputs: list[list[int]]
    layers: tuple[DenseLayer, DenseLayer]
    labels: list[int]
    float_hidden: list[list[float]]
    float_scores: list[list[float]]


def _dense_float(values: list[list[float]], weights: list[list[float]], bias: list[float],
                 relu: bool) -> list[list[float]]:
    columns = list(zip(*weights))
    outputs = [[sum(left * right for left, right in zip(row, column)) + offset
                for column, offset in zip(columns, bias)] for row in values]
    if relu:
        return [[max(0.0, value) for value in row] for row in outputs]
    return outputs


def _dense_int(weights: list[list[float]], bias: list[float], relu: bool,
               input_scale: float, output_scale: float) -> DenseLayer:
    weight_scale = symmetric_scale(weights)
    multiplier, shift = fixed_scale(input_scale * weight_scale / output_scale)
    return DenseLayer(quantize_i8(weights, weight_scale), quantize_bias(bias, input_scale, weight_scale),
                      relu, multiplier, shift, output_scale)


def workload() -> Workload:
    """Construct eight noisy images and a hand-designed 8→8→4 detector network."""
    rng = Random(SEED)
    samples = [[1.0 - rng.uniform(0.0, 0.14) if pixel in pattern else rng.uniform(0.0, 0.14)
                for pixel in range(8)] for pattern in PATTERNS]
    # A detector responds to lit template pixels and penalizes extra lit pixels.
    first_weights = [[0.9 if pixel in pattern else -0.65 for pattern in PATTERNS] for pixel in range(8)]
    first_bias = [0.7 - 0.9 * len(pattern) for pattern in PATTERNS]
    # Each class receives the positive output of its two detectors.
    second_weights = [[0.75 if detector // 2 == label else -0.10 for label in range(4)]
                      for detector in range(len(PATTERNS))]
    second_bias = [-0.02, 0.01, 0.0, 0.015]
    pixel_scale = hidden_scale = output_scale = 1.0 / 127
    float_hidden = _dense_float(samples, first_weights, first_bias, True)
    float_scores = _dense_float(float_hidden, second_weights, second_bias, False)
    layers = (
        _dense_int(first_weights, first_bias, True, pixel_scale, hidden_scale),
        _dense_int(second_weights, second_bias, False, hidden_scale, output_scale),
    )
    labels = [detector // 2 for detector in range(len(PATTERNS))]
    return Workload(quantize_i8(samples, pixel_scale), layers, labels, float_hidden, float_scores)


def predictions(rows: Matrix | list[list[float]]) -> list[int]:
    return [max(range(len(row)), key=row.__getitem__) for row in rows]


def report() -> dict:
    demo = workload()
    first, second = demo.layers
    hidden = first.run(demo.inputs)
    scores = second.run(hidden)
    fixed_labels = predictions(scores)
    float_labels = predictions(demo.float_scores)
    return {
        "schema_version": 1,
        "execution": "software_reference",
        "workload": "noisy 2x4 pattern classifier",
        "training": "hand-designed detector weights",
        "dimensions": [8, 8, 4],
        "seed": SEED,
        "samples": len(demo.labels),
        "classes": LABELS,
        "labels": demo.labels,
        "float_predictions": float_labels,
        "fixed_predictions": fixed_labels,
        "int8_logits": scores,
        "float_correct": sum(expected == actual for expected, actual in zip(demo.labels, float_labels)),
        "fixed_correct": sum(expected == actual for expected, actual in zip(demo.labels, fixed_labels)),
        "prediction_agreement": sum(expected == actual for expected, actual in zip(float_labels, fixed_labels)),
        "hidden_quantization_error": error_metrics(demo.float_hidden, dequantize(hidden, first.output_scale)),
        "output_quantization_error": error_metrics(demo.float_scores, dequantize(scores, second.output_scale)),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
