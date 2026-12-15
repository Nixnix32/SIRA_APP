"""Auto-discovery of the source workbook (S17): safe stop when several
.xlsx files share a directory — list the candidates, never pick silently.
Discovery is by name pattern only; file contents are irrelevant here."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from etl_casos.excel_reader import ExcelFormatError, find_single_excel  # noqa: E402


def _touch(*parts: str) -> Path:
    p = Path(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")
    return p


class TestFindSingleExcel(unittest.TestCase):
    def test_missing_directory_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(find_single_excel(Path(tmp) / "nope"))

    def test_empty_directory_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(find_single_excel(Path(tmp)))

    def test_single_nested_file_any_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            expected = _touch(tmp, "dataset", "cualquier nombre.xlsx")
            self.assertEqual(find_single_excel(Path(tmp)), expected)

    def test_multiple_lists_candidates_and_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            _touch(tmp, "uno.xlsx")
            _touch(tmp, "sub", "dos.xlsx")
            with self.assertRaises(ExcelFormatError) as ctx:
                find_single_excel(Path(tmp))
            message = str(ctx.exception)
            self.assertIn("uno.xlsx", message)
            self.assertIn("dos.xlsx", message)

    def test_excel_lockfile_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            _touch(tmp, "~$DATA 100.xlsx")
            expected = _touch(tmp, "DATA 100.xlsx")
            self.assertEqual(find_single_excel(Path(tmp)), expected)


if __name__ == "__main__":
    unittest.main()
