"""Streaming reader for the source workbook (constant memory, tolerant header matching)."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Iterator, Optional

import openpyxl

from .errors import LoadError


class ExcelFormatError(LoadError):
    """The workbook, sheet or header does not look like the expected export."""


def find_single_excel(directory: str | Path) -> Path | None:
    """Return the only ``.xlsx`` under *directory* (recursive), by pattern only.

    ``None`` when the directory is missing or holds no workbook. When several
    workbooks match, raises listing every candidate (safe stop): picking one
    silently could load the wrong cases. Excel lockfiles (``~$…``) and hidden
    files are ignored.
    """
    base = Path(directory)
    if not base.is_dir():
        return None
    candidates = sorted(
        p for p in base.rglob("*.xlsx")
        if p.is_file() and not p.name.startswith(("~$", "."))
    )
    if not candidates:
        return None
    if len(candidates) > 1:
        listing = "\n".join(f"  - {p}" for p in candidates)
        raise ExcelFormatError(
            f"Hay varios archivos .xlsx en {base}:\n{listing}\n"
            "Deja uno solo en ese directorio o define EXCEL_PATH."
        )
    return candidates[0]


#: Source columns that are intentionally NOT loaded (COMUNIDAD, SECTOR, CATEGORIA, SUBCATEG,
#: EXTCATEG, CATEG ADI, CATEG NIVEL5, Consideracion): the downstream model categorizes from the text.
#: canonical key -> accepted header spellings (already in :func:`header_key` form)
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "codigo_caso": ("CODIGO CASO", "CODIGO DE CASO", "ID CASO", "CODIGO"),
    "cedula": ("CEDULA", "CI", "CEDULA SOLICITANTE", "CEDULA DENUNCIANTE"),
    "denunciante": ("DENUNCIANTE", "SOLICITANTE", "NOMBRE"),
    "telefono": ("TELEFONO", "TELEFONO 1", "TELEFONO PRINCIPAL"),
    "telefono_alt": ("TELEFONO ALT", "TELEFONO ALTERNO", "TELEFONO 2"),
    "estado": ("ESTADO",),
    "municipio": ("MUNICIPIO",),
    "parroquia": ("PARROQ", "PARROQUIA"),
    "direccion": ("DIRECCION",),
    "descrip": ("DESCRIP", "DESCRIPCION"),
    "estatus": ("ESTATUS", "ESTADO CASO"),
    "fecha": ("FECHA", "FECHA CREACION"),
    "fecha_estatus": ("FECHA ESTATUS",),
    "asunto": ("ASUNTO",),
}
DISPLAY_NAMES = {"codigo_caso": "CODIGO CASO"}
REQUIRED = ("codigo_caso",)


def header_key(value: Any) -> str:
    """``'Teléfono Alt.'`` -> ``'TELEFONO ALT'`` (accent/case/punctuation-insensitive)."""
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()


_ALIAS_TO_KEY = {alias: key for key, aliases in COLUMN_ALIASES.items() for alias in aliases}


class ExcelSheet:
    """Context manager exposing ``rows()`` as ``(excel_row_number, {canonical_key: value})``."""

    def __init__(self, path: str | Path, sheet: str):
        self.path, self.sheet = Path(path), sheet
        self._wb: Optional[openpyxl.Workbook] = None
        self._ws = None
        self._header_row = 0
        self.columns: dict[str, int] = {}

    # -- lifecycle ---------------------------------------------------------------
    def __enter__(self) -> "ExcelSheet":
        if not self.path.is_file():
            raise ExcelFormatError(f"Archivo no encontrado: {self.path}")
        self._wb = openpyxl.load_workbook(self.path, read_only=True, data_only=True)
        if self.sheet not in self._wb.sheetnames:
            names = ", ".join(self._wb.sheetnames)
            self.__exit__(None, None, None)
            raise ExcelFormatError(f"Hoja '{self.sheet}' no existe. Hojas disponibles: {names}")
        self._ws = self._wb[self.sheet]
        self._ws.reset_dimensions()  # exports often declare a wrong <dimension>; re-scan instead
        self._find_header()
        return self

    def __exit__(self, *exc) -> None:
        if self._wb is not None:
            self._wb.close()
            self._wb = None

    # -- header --------------------------------------------------------------------
    def _find_header(self) -> None:
        for number, row in enumerate(self._ws.iter_rows(min_row=1, values_only=True), start=1):
            if any(cell is not None and str(cell).strip() for cell in row):
                self._header_row = number
                for index, cell in enumerate(row):
                    key = _ALIAS_TO_KEY.get(header_key(cell))
                    if key and key not in self.columns:
                        self.columns[key] = index
                break
        missing_required = [DISPLAY_NAMES.get(k, k) for k in REQUIRED if k not in self.columns]
        if missing_required:
            raise ExcelFormatError(
                f"Columna obligatoria no encontrada: {', '.join(missing_required)} "
                f"(hoja '{self.sheet}')"
            )

    @property
    def columnas_detectadas(self) -> list[str]:
        return list(self.columns)

    @property
    def columnas_ausentes(self) -> list[str]:
        return [key for key in COLUMN_ALIASES if key not in self.columns]

    # -- data ----------------------------------------------------------------------
    def rows(self) -> Iterator[tuple[int, dict[str, Any]]]:
        width = max(self.columns.values()) + 1
        for number, row in enumerate(
            self._ws.iter_rows(min_row=self._header_row + 1, values_only=True),
            start=self._header_row + 1,
        ):
            padded = tuple(row) + (None,) * (width - len(row))
            yield number, {key: padded[idx] for key, idx in self.columns.items()}
