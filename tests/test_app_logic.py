from __future__ import annotations

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from check_part_usage import Node, SHEETS, classify, report_rows, save_reports, MAX_LEVEL
from input_utils import parse_part_numbers, parse_location_overrides


class InputTests(unittest.TestCase):
    def test_preserves_leading_zero_and_order(self):
        self.assertEqual(parse_part_numbers('006722, 225917\n006722'), ['006722', '225917'])

    def test_csv_header_and_multicolumn(self):
        parts = parse_part_numbers('', 'parts.csv', b'Part Number\n006722\n225917\n')
        self.assertEqual(parts, ['006722', '225917'])

    def test_facility_overrides(self):
        overrides = parse_location_overrides('VN1=73013, MF1=12345')
        self.assertEqual(overrides['VN1'], {73013})
        self.assertEqual(overrides['MF1'], {12345})

    def test_reject_bad_input(self):
        for invalid in ('', 'ABCDE/FG', 'X'*61):
            with self.assertRaises(ValueError):
                parse_part_numbers(invalid)

    def test_limit(self):
        with self.assertRaises(ValueError):
            parse_part_numbers(' '.join(str(i) for i in range(51)))


class OriginalLogicTests(unittest.TestCase):
    def test_classification_is_unchanged(self):
        self.assertEqual(classify('955-ABC'), 'equipment')
        self.assertEqual(classify('DP123'), 'equipment')
        self.assertIsNone(classify('60-4304E'))
        self.assertEqual(classify('944-0002'), 'document')
        self.assertEqual(MAX_LEVEL, 5)

    def test_report_sheets_and_excel(self):
        from openpyxl import load_workbook
        sample_node = Node('225917', 'VN1', (('225917','VN1'),), status='no_subassemblies')
        refs = {('225917','VN1'): {('document', '944-0002'), ('equipment','955-0001')}}
        counts = {('944-0002','VN1'):(1,0),('955-0001','VN1'):(2,1)}
        assets = {('955-0001','VN1'):[(110,'955-0001-001',73013,'VIETNAM VN','Active')]}
        status = {('955-0001','VN1'):'matched'}
        data=report_rows([sample_node],refs,counts,status,assets,{'225917'})
        self.assertEqual(tuple(data),('bom','documents','equipment'))
        self.assertEqual(len(data['bom']),1)
        self.assertEqual(len(data['documents']),1)
        self.assertEqual(len(data['equipment']),1)
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'report.xlsx'
            save_reports(data,file)
            wb=load_workbook(file,read_only=True,data_only=True)
            self.assertEqual(wb.sheetnames,['BOM','Documents','Equipment'])
            self.assertEqual(wb['Equipment']['B2'].value,'VN1')
            self.assertEqual(wb['Equipment']['I2'].value,'VN1')
            self.assertEqual(wb['Equipment']['O2'].value,'matched')
            wb.close()


if __name__ == '__main__':
    unittest.main()
