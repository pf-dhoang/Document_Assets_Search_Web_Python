"""Pure parsing helpers reused by the Streamlit UI and tests."""
from __future__ import annotations

import csv
import io
import re

from check_part_usage import clean, parse_locations

HEADER_NAMES = {'PART', 'PART_NUMBER', 'PART_NUMBERS', 'PRODUCT', 'PRODUCT_NUMBER'}
MAX_PARTS = 50
MAX_UPLOAD_BYTES = 1_000_000


def parse_part_numbers(text: str, uploaded_name: str | None = None,
                       uploaded_content: bytes | None = None, max_parts: int = MAX_PARTS) -> list[str]:
    """Preserve leading zeros in text inputs; deduplicate without sorting."""
    values = (text or '').splitlines()
    if uploaded_content is not None:
        if len(uploaded_content) > MAX_UPLOAD_BYTES:
            raise ValueError('Uploaded list is too large (maximum 1 MB).')
        filename = (uploaded_name or '').lower()
        if not filename.endswith(('.csv', '.txt')):
            raise ValueError('Upload a CSV or TXT file, not an Excel workbook.')
        try:
            content = uploaded_content.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('CSV/TXT file must use UTF-8 encoding.') from exc
        values.extend(cell for line in csv.reader(io.StringIO(content)) for cell in line)
    parts: list[str] = []
    seen: set[str] = set()
    for chunk in values:
        if '_'.join(chunk.strip().upper().split()) in HEADER_NAMES:
            continue
        for value in re.split(r'[,;\s]+', chunk.strip()):
            part = clean(value)
            if not part or '_'.join(part.split()) in HEADER_NAMES:
                continue
            if len(part) > 60 or '/' in part:
                raise ValueError(f'Invalid part number: {part[:65]!r}. Maximum 60 characters and no "/".')
            if part not in seen:
                parts.append(part)
                seen.add(part)
    if not parts:
        raise ValueError('Enter at least one part number or upload a CSV/TXT list.')
    if len(parts) > max_parts:
        raise ValueError(f'Maximum {max_parts} distinct part numbers per web request. Split large batches.')
    return parts


def parse_location_overrides(text: str):
    """One FACILITY=LOCATION_ID per line; validation remains in the CLI module."""
    tokens = [piece.strip() for piece in re.split(r'[\s,;]+', text or '') if piece.strip()]
    return parse_locations(tokens)
