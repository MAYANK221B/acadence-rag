"""Parse an uploaded PDF into Docling's structured document format."""

from pathlib import Path


def convert_pdf(
    pdf_path: Path, max_pages: int | None = None, *, page_limit: int | None = None
):
    # Import here so unit tests of metadata handling do not load PDF models.
    from docling.document_converter import DocumentConverter

    pdf_path = pdf_path.expanduser().resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF does not exist: {pdf_path}")
    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("Milestone 1 only supports PDF resources")
    if max_pages is not None and max_pages < 1:
        raise ValueError("max_pages must be positive")

    converter = DocumentConverter()
    options = {"page_range": (1, max_pages)} if max_pages else {}
    if page_limit is not None:
        options["max_num_pages"] = page_limit
    result = converter.convert(str(pdf_path), **options)
    if page_limit is not None and result.status.value.lower() != "success":
        raise ValueError("Incomplete PDF conversion")
    return result.document
