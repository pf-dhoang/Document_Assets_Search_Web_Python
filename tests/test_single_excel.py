from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from excel_export import EXPECTED_SHEETS, build_single_excel, excel_sheet_names


def example_xlsx(sheet_names):
    """Create a tiny OOXML fixture without a spreadsheet dependency."""
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    sheets_xml = ''.join(
        f'<sheet name="{name}" sheetId="{i+1}"/>'
        for i, name in enumerate(sheet_names)
    )
    document = f'<workbook xmlns="{ns}"><sheets>{sheets_xml}</sheets></workbook>'
    result = BytesIO()
    with ZipFile(result, 'w') as z:
        z.writestr('xl/workbook.xml', document)
    return result.getvalue()


class OneExcelExportTests(unittest.TestCase):
    def test_one_workbook_three_sheets(self):
        fixture = example_xlsx(EXPECTED_SHEETS)
        reports = {'bom': [], 'documents': [], 'equipment': []}
        def mock_writer(data, path):
            self.assertIs(data, reports)
            Path(path).write_bytes(fixture)
        with patch('excel_export.save_reports', side_effect=mock_writer) as writer:
            content = build_single_excel(reports)
            self.assertEqual(writer.call_count, 1)
        self.assertEqual(content, fixture)
        self.assertEqual(excel_sheet_names(content), EXPECTED_SHEETS)

    def test_rejects_missing_sheets(self):
        fixture = example_xlsx(('BOM',))
        reports = {'bom': [], 'documents': [], 'equipment': []}
        with patch('excel_export.save_reports', side_effect=lambda data, path: Path(path).write_bytes(fixture)):
            with self.assertRaisesRegex(ValueError, 'Unexpected Excel sheets'):
                build_single_excel(reports)

    def test_rejects_missing_report_data(self):
        with self.assertRaises(ValueError):
            build_single_excel({'bom': []})


if __name__ == '__main__':
    unittest.main()
