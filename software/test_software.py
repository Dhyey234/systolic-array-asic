"""Run the host-side unit checks with python3 -m unittest software.test_software."""

import math
import random
import unittest

from software.configure import Problem, configuration
from software.quantization import fixed_scale, quantize_bias, quantize_i8, round_away, symmetric_scale
from software.reference import I32_MAX, I32_MIN, mac_i32, matmul, postprocess, requantize_i8
from software.schedule import blocked_matmul, output_tiles, wavefront
from software.workload import report


class SoftwareTest(unittest.TestCase):
    def test_wrap_and_epilogue_order(self) -> None:
        self.assertEqual(mac_i32(I32_MAX, -128, -128), I32_MIN + 16383)
        self.assertEqual(postprocess(1, I32_MAX, relu=True), 0)
        self.assertEqual(postprocess(3, relu=True, requantize=True, multiplier=-1), -3)

    def test_integer_rounding_and_saturation(self) -> None:
        self.assertEqual([requantize_i8(v, 1, 1) for v in (-3, -1, 1, 3)], [-2, -1, 1, 2])
        self.assertEqual(requantize_i8(I32_MIN, I32_MIN, 31), 127)
        self.assertEqual(requantize_i8(I32_MIN, 1, 0), -128)
        self.assertEqual(requantize_i8(I32_MAX, 1, 0), 127)

    def test_quantizer_and_scale_encoding(self) -> None:
        self.assertEqual([round_away(x) for x in (-2.5, -0.5, 0.5, 1.5)], [-3, -1, 1, 2])
        self.assertEqual(round_away(math.nextafter(0.5, 0)), 0)
        self.assertEqual(quantize_i8([[-2.0, 0.25, 10.0]], 1.0 / 127), [[-128, 32, 127]])
        self.assertEqual(quantize_i8([[-1e300, 1e300]], 1e-300), [[-128, 127]])
        self.assertEqual(symmetric_scale([[math.ulp(0.0)]]), math.ulp(0.0))
        self.assertEqual(quantize_bias([-0.015625], 0.25, 0.125), [-1])
        self.assertEqual(fixed_scale(0.5), (1 << 30, 31))
        self.assertEqual(fixed_scale(1), (1 << 30, 30))
        self.assertEqual(fixed_scale(-1), (I32_MIN, 31))

    def test_wavefront_visits_each_mac_once(self) -> None:
        rows, columns, inner = 7, 6, 3
        scheduled = [mac for tile in output_tiles(rows, columns, 4)
                     for cycle in wavefront(tile, inner) for mac in cycle]
        expected = [(r, c, k) for r in range(rows) for c in range(columns) for k in range(inner)]
        self.assertCountEqual(scheduled, expected)

    def test_host_blocking_reduces_before_epilogue(self) -> None:
        rng = random.Random(123)
        a = [[rng.randrange(-128, 128) for _ in range(11)] for _ in range(7)]
        b = [[rng.randrange(-128, 128) for _ in range(6)] for _ in range(11)]
        bias = [I32_MIN, I32_MAX, 12, -100, 0, 1000]
        for tile_size in (1, 3, 8, 32):
            options = {"relu": True, "requantize": True, "multiplier": 75, "shift": 17}
            with self.subTest(tile_size=tile_size):
                self.assertEqual(blocked_matmul(a, b, bias, max_dim=tile_size, **options),
                                 matmul(a, b, bias, **options))

    def test_host_command_encodings(self) -> None:
        fixture = configuration(Problem([[-1], [7]], [[1, 2]], bias=[0, 1]), max_dim=8)
        self.assertEqual(fixture["shape_mnk"], [2, 2, 1])
        self.assertEqual(fixture["expected_output"], [[-1, -1], [7, 15]])
        writes = {op["address"]: op["data"] for op in fixture["transactions"] if op["op"] == "write"}
        reads = {op["address"]: op["expect"] for op in fixture["transactions"]
                 if op["op"] == "read" and "expect" in op}
        self.assertEqual(writes[0x1000], 255)
        self.assertEqual(writes[0x1020], 7)
        self.assertEqual(writes[0x3004], 1)
        self.assertEqual(reads[0x4004], 0xFFFFFFFF)
        self.assertEqual(reads[0x4024], 15)
        with self.assertRaises(ValueError):
            configuration(Problem([[0]], [[0]]), max_dim=3)

    def test_workload(self) -> None:
        result = report()
        self.assertEqual(result["fixed_correct"], 8)
        self.assertEqual(result["prediction_agreement"], 8)
        self.assertLess(result["output_quantization_error"]["max_absolute_error"], 0.012)


if __name__ == "__main__":
    unittest.main()
