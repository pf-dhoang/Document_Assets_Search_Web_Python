"""Optional background Excel report; does not start or deploy the Streamlit web server.

The Prefect process worker can pull this flow from GitHub without Docker.
"""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import sys

from prefect import flow, get_run_logger

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from check_part_usage import clean, run, save_reports
from input_utils import parse_part_numbers, parse_location_overrides


@flow(name='document-assets-report', log_prints=True)
def document_assets_report(parts: list[str], facilities: list[str] | None = None,
                           locations: list[str] | None = None) -> str:
    """Generate an Excel report using read-only DB connections and a secured output folder."""
    log = get_run_logger()
    raw_parts = parse_part_numbers('\n'.join(parts))
    env = os.environ.get('DOCUMENT_ASSETS_ENV_FILE')
    output_dir = os.environ.get('DOCUMENT_ASSETS_REPORT_DIR')
    if not env or not output_dir:
        raise RuntimeError('Set DOCUMENT_ASSETS_ENV_FILE and DOCUMENT_ASSETS_REPORT_DIR for the Prefect worker.')
    settings = Path(env)
    if not settings.is_file():
        raise FileNotFoundError('DOCUMENT_ASSETS_ENV_FILE is missing on the worker.')
    directory = Path(output_dir)
    if not directory.is_dir():
        raise FileNotFoundError('Create DOCUMENT_ASSETS_REPORT_DIR with restricted permissions before running.')
    selected = {clean(f) for f in (facilities or [])}
    overrides = parse_location_overrides('\n'.join(locations or []))
    log.info('Starting Document Assets report for %s part number(s).', len(raw_parts))
    data = run(raw_parts, selected, overrides, settings)
    out = directory / f'document_assets_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx'
    save_reports(data, out)
    log.info('BOM=%s Documents=%s Equipment=%s; report saved to secured output folder.',
             len(data['bom']), len(data['documents']), len(data['equipment']))
    return str(out)
