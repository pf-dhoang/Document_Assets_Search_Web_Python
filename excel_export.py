"""Single Excel workbook export using the unchanged original report writer.

Keeps the source workbook layout/formatting intact, and verifies that one
.xlsx contains exactly the expected three worksheets before it is offered
as a browser download.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from check_part_usage import save_reports

EXPECTED_SHEETS = ("BOM", "Documents", "Equipment")
WORKBOOK_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def excel_sheet_names(xlsx_bytes: bytes) -> tuple[str, ...]:
    """Read workbook's sheet names without altering its contents."""
    try:
        with ZipFile(BytesIO(xlsx_bytes)) as archive:
            book_xml = archive.read("xl/workbook.xml")
    except (BadZipFile, KeyError) as exc:
        raise ValueError("Generated report is not a valid Excel workbook.") from exc
    try:
        root = ElementTree.fromstring(book_xml)
    except ElementTree.ParseError as exc:
        raise ValueError("Generated Excel workbook metadata is invalid.") from exc
    return tuple(
        entry.attrib["name"]
        for entry in root.findall(f".//{{{WORKBOOK_NS}}}sheets/{{{WORKBOOK_NS}}}sheet")
    )


def build_single_excel(reports: dict) -> bytes:
    """Return exactly one .xlsx containing BOM, Documents and Equipment.

    Original save_reports is intentionally preserved, including its
    columns, styles, data ordering, numeric/text types and filters.
    No 3 separate Excel files or ZIP reports are created.
    """
    if not isinstance(reports, dict) or set(reports) != {"bom", "documents", "equipment"}:
        raise ValueError("Expected report data for BOM, Documents and Equipment.")
    with TemporaryDirectory(prefix="document-assets-export-") as folder:
        output = Path(folder) / "document_assets_combined.xlsx"
        save_reports(reports, output)
        result = output.read_bytes()
    found = excel_sheet_names(result)
    if found != EXPECTED_SHEETS:
        raise ValueError(
            f"Unexpected Excel sheets: {found!r}; expected {EXPECTED_SHEETS!r}."
        )
    return result
