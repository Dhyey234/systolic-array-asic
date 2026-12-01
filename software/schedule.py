"""Software tiling and an analytical model of output-stationary data arrival."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from software.reference import Matrix, matmul, matrix_shape, postprocess, wrap_i32


@dataclass(frozen=True)
class Tile:
    row: int
    column: int
    rows: int
    columns: int


def output_tiles(rows: int, columns: int, tile_size: int) -> Iterator[Tile]:
    """Yield output tiles in row-major tile order, clipping boundary tiles."""
    if min(rows, columns, tile_size) <= 0:
        raise ValueError("rows, columns, and tile_size must be positive")
    for row in range(0, rows, tile_size):
        for column in range(0, columns, tile_size):
            yield Tile(row, column, min(tile_size, rows - row), min(tile_size, columns - column))


def wavefront(tile: Tile, inner: int) -> Iterator[list[tuple[int, int, int]]]:
    """Yield logical (row, column, reduction index) MACs for each active wave."""
    if min(tile.rows, tile.columns, inner) <= 0:
        raise ValueError("tile dimensions and inner must be positive")
    for cycle in range(inner + tile.rows + tile.columns - 2):
        yield [
            (tile.row + row, tile.column + col, cycle - row - col)
            for row in range(tile.rows)
            for col in range(tile.columns)
            if 0 <= cycle - row - col < inner
        ]


def blocked_matmul(
    a: Matrix,
    b: Matrix,
    bias: Sequence[int] | None = None,
    *,
    max_dim: int,
    relu: bool = False,
    requantize: bool = False,
    multiplier: int = 1,
    shift: int = 0,
) -> list[list[int]]:
    """Emulate host blocking for matrices larger than the hardware buffers.

    Each subjob returns raw INT32. The host combines K chunks modulo 2^32
    before applying the epilogue once per element.
    """
    rows, inner = matrix_shape(a, "A")
    b_rows, columns = matrix_shape(b, "B")
    if inner != b_rows:
        raise ValueError("A's column count must equal B's row count")
    if bias is None:
        bias = [0] * columns
    if len(bias) != columns:
        raise ValueError("bias must have one signed INT32 element per output column")

    result = [[0] * columns for _ in range(rows)]
    for tile in output_tiles(rows, columns, max_dim):
        row_end = tile.row + tile.rows
        column_end = tile.column + tile.columns
        accumulators = [[0] * tile.columns for _ in range(tile.rows)]
        for start in range(0, inner, max_dim):
            end = min(inner, start + max_dim)
            partial = matmul(
                [row[start:end] for row in a[tile.row:row_end]],
                [row[tile.column:column_end] for row in b[start:end]],
            )
            for row in range(tile.rows):
                for col in range(tile.columns):
                    accumulators[row][col] = wrap_i32(accumulators[row][col] + partial[row][col])

        for row in range(tile.rows):
            for col in range(tile.columns):
                column = tile.column + col
                result[tile.row + row][column] = postprocess(
                    accumulators[row][col], bias[column], relu=relu, requantize=requantize,
                    multiplier=multiplier, shift=shift,
                )
    return result
