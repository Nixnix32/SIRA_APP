"""Command line entry point: ``python -m etl_casos <archivo.xlsx|directorio> --db casos.db``."""
from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

from .errors import LoadError
from .excel_reader import ExcelFormatError, find_single_excel
from .loader import load_excel
from .report import build_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="etl_casos",
        description="Limpia y normaliza un Excel de casos y lo carga en SQLite (sin descartar filas duplicadas).",
    )
    p.add_argument("excel", type=Path, help="Archivo .xlsx de origen o directorio que contiene exactamente uno")
    p.add_argument("--db", type=Path, default=Path("casos_limpios.db"), help="SQLite de salida (def.: casos_limpios.db)")
    p.add_argument("--hoja", default="Hoja1", help="Nombre de la hoja (def.: Hoja1)")
    p.add_argument("--lote", type=int, default=2000, help="Filas por lote de inserción (def.: 2000)")
    p.add_argument("--reemplazar", action="store_true", help="Borra la base de datos antes de cargar")
    p.add_argument("--forzar", action="store_true", help="Permite volver a cargar un archivo ya cargado (añade filas)")
    p.add_argument("--reporte", type=Path, help="Guarda además el reporte en este archivo de texto")
    p.add_argument("--ejemplos", type=int, default=4, help="Ejemplos antes/después por campo (def.: 4)")
    p.add_argument("-v", "--verbose", action="store_true", help="Log detallado por lote")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        excel_path = args.excel
        if args.excel.is_dir():
            found = find_single_excel(args.excel)
            if found is None:
                raise ExcelFormatError(
                    f"No se encontro ningun .xlsx en {args.excel}")
            excel_path = found
        stats = load_excel(
            excel_path, args.db, sheet=args.hoja, batch_size=args.lote,
            replace=args.reemplazar, force=args.forzar,
        )
    except LoadError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    conn = sqlite3.connect(args.db)
    try:
        report = build_report(conn, stats, examples=args.ejemplos)
    finally:
        conn.close()
    print(report)
    if args.reporte:
        args.reporte.write_text(report + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
