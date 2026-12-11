"""Format Docling tables and split rows within the embedding budget."""

from collections.abc import Callable

from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS, embedding_input
from acadence_rag.ingestion.text_splitter import SplitError, split_large_text


class TableLayoutError(ValueError):
    """The table cannot be represented safely as labeled rows."""


def extract_table_rows(table_data) -> list[list[str]]:
    if isinstance(table_data, dict):
        return [[cell["text"] for cell in row] for row in table_data["grid"]]
    return [[cell.text for cell in row] for row in table_data.grid]


def docling_table_rows(data) -> list[list[str]]:
    """Check source cells before reading Docling's dense, padded grid."""
    positions = set()
    cells = data.table_cells
    if (
        not cells
        or data.num_rows < 1
        or data.num_cols < 1
        or data.orientation != "rot_0"
    ):
        raise TableLayoutError("Empty or rotated table")

    for cell in cells:
        row, col = cell.start_row_offset_idx, cell.start_col_offset_idx
        if (
            not (0 <= row < data.num_rows and 0 <= col < data.num_cols)
            or (row, col) in positions
            or cell.row_span != 1
            or cell.col_span != 1
            or cell.end_row_offset_idx != row + 1
            or cell.end_col_offset_idx != col + 1
            or cell.row_section
            or cell.fillable
            or getattr(cell, "ref", None) is not None
            or (cell.column_header and row != 0)
        ):
            raise TableLayoutError("Unsupported source cell layout")
        positions.add((row, col))

    rows = extract_table_rows(data)
    if not any(value.strip() for row in rows for value in row):
        raise TableLayoutError("Table contains no text")
    labels = [f"Column {index}" for index in range(1, data.num_cols + 1)]
    if any(cell.column_header for cell in cells):
        if any(not cell.column_header and cell.text.strip() for cell in data.grid[0]):
            raise TableLayoutError("Ambiguous column header row")
        headers = rows.pop(0)
        labels = [header if header else label for header, label in zip(headers, labels)]
    return [labels, *rows]


def format_table_row(headers: list[str], row: list[str]) -> str:
    return "\n".join(
        f"{header}: {value}" for header, value in zip(headers, row, strict=True)
    )


def split_table_rows(
    rows: list[list[str]],
    count_tokens: Callable[[str], int],
    heading: str = "",
    max_tokens: int = MAX_EMBEDDING_TOKENS,
    *,
    tokenizer=None,
) -> list[str]:
    if not rows:
        return []

    headers = rows[0]
    if not headers or any(len(row) != len(headers) for row in rows):
        raise TableLayoutError("Table rows have inconsistent widths")

    def fits(text: str) -> bool:
        return count_tokens(embedding_input(heading, text)) <= max_tokens

    if len(rows) == 1:
        return ["\n".join(headers)]

    chunks = []
    current = ""
    for row_number, row in enumerate(rows[1:], start=1):
        row_label = f"Row {row_number}"
        formatted = f"{row_label}\n{format_table_row(headers, row)}"
        candidate = f"{current}\n\n{formatted}" if current else formatted
        if fits(candidate):
            current = candidate
            continue

        if current:
            chunks.append(current)
            current = ""
        if fits(formatted):
            current = formatted
            continue
        if tokenizer is None:
            raise SplitError("A tokenizer is required to split an oversized table row")

        for header, value in zip(headers, row, strict=True):
            prefix = f"{row_label}\n{header}: "
            # The value belongs on the same line as its label during validation.
            pieces = split_large_text(
                value,
                lambda piece, prefix=prefix: count_tokens(
                    embedding_input(heading, prefix + piece)
                ),
                tokenizer,
                max_tokens=max_tokens,
            )
            for piece in pieces or [""]:
                fragment = prefix + piece
                if not fits(fragment):
                    raise SplitError("Table row label exceeds the embedding budget")
                chunks.append(fragment)

    if current:
        chunks.append(current)
    return chunks
