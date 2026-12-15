"""Human-readable cleaning report built from the loaded SQLite database."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional, Union

from .loader import LoadStats

NULL_COLUMNS = {
    "casos": (
        "codigo_caso", "solicitante_id", "denunciante", "telefono_raw", "telefono_alt_raw",
        "direccion_id", "direccion", "estatus", "fecha", "fecha_estatus",
    ),
    "textos_limpios": (
        "asunto_limpio", "descripcion_limpia", "texto_entrada_modelo", "ubicacion_texto",
    ),
}
EXAMPLE_SOURCES = (
    ("Asunto", "textos_limpios", "asunto_raw", "asunto_limpio"),
    ("Descripción", "textos_limpios", "descripcion_raw", "descripcion_limpia"),
    ("Dirección", "casos", "direccion_raw", "direccion"),
    ("Denunciante", "casos", "denunciante_raw", "denunciante"),
)


def _scalar(conn: sqlite3.Connection, sql: str, *args: Any) -> int:
    row = conn.execute(sql, args).fetchone()
    return int(row[0] or 0)


def _short(value: Optional[str], width: int = 150) -> str:
    text = repr(value)
    return text if len(text) <= width else text[: width - 3] + "..."


def _pct(part: int, total: int) -> str:
    return f"{100 * part / total:5.1f}%" if total else "  n/a"


def _stats_dict(conn: sqlite3.Connection, stats: Union[LoadStats, dict, None]) -> dict[str, Any]:
    if isinstance(stats, LoadStats):
        return stats.to_dict()
    if isinstance(stats, dict):
        return stats
    row = conn.execute("SELECT resumen_json FROM cargas ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row and row[0] else {}


def build_report(
    conn: sqlite3.Connection, stats: Union[LoadStats, dict, None] = None, examples: int = 4
) -> str:
    s = _stats_dict(conn, stats)
    out: list[str] = []
    add = out.append
    casos = _scalar(conn, "SELECT COUNT(*) FROM casos")

    add("=" * 72)
    add("REPORTE DE LIMPIEZA Y CARGA")
    add("=" * 72)
    add(f"Archivo: {s.get('archivo', '?')}  |  Hoja: {s.get('hoja', '?')}  |  Carga #{s.get('carga_id', '?')}")
    add(f"Filas leídas:            {s.get('filas_leidas', 0):>8}")
    add(f"Filas vacías omitidas:   {s.get('filas_vacias', 0):>8}")
    add(f"Filas cargadas (casos):  {s.get('filas_cargadas', 0):>8}")
    if s.get("columnas_ausentes"):
        add(f"Columnas no presentes en el Excel: {', '.join(s['columnas_ausentes'])}")

    add("\n-- Registros por tabla (base completa) " + "-" * 32)
    for table in ("cargas", "solicitantes", "telefonos", "solicitante_telefonos", "direcciones", "casos", "caso_telefonos", "textos_limpios"):
        add(f"{table:<24}{_scalar(conn, f'SELECT COUNT(*) FROM {table}'):>10}")

    add("\n-- Cédulas " + "-" * 61)
    con_cedula = _scalar(conn, "SELECT COUNT(*) FROM casos WHERE solicitante_id IS NOT NULL")
    add(f"Casos con cédula válida:       {con_cedula:>8}  ({_pct(con_cedula, casos).strip()})")
    add(f"Casos sin cédula (vacía):      {s.get('cedulas_vacias', 0):>8}")
    add(f"Casos con cédula inválida:     {s.get('cedulas_invalidas', 0):>8}  (se conserva el caso; valor original en cedula_raw)")
    add(f"Solicitantes únicos:           {_scalar(conn, 'SELECT COUNT(*) FROM solicitantes'):>8}")
    multi = _scalar(conn, "SELECT COUNT(*) FROM (SELECT solicitante_id FROM casos WHERE solicitante_id IS NOT NULL GROUP BY 1 HAVING COUNT(*) > 1)")
    add(f"Solicitantes con >1 caso:      {multi:>8}  (máx. {_scalar(conn, 'SELECT MAX(n) FROM (SELECT COUNT(*) n FROM casos WHERE solicitante_id IS NOT NULL GROUP BY solicitante_id)')} casos)")
    for example in s.get("ejemplos_invalidos", {}).get("cedulas_invalidas", [])[:5]:
        add(f"    inválida -> {example}")

    add("\n-- Teléfonos " + "-" * 59)
    add(f"Teléfonos únicos válidos:      {_scalar(conn, 'SELECT COUNT(*) FROM telefonos'):>8}")
    add(f"Casos con ≥1 teléfono válido:  {_scalar(conn, 'SELECT COUNT(DISTINCT caso_id) FROM caso_telefonos'):>8}")
    add(f"Teléfonos inválidos descartados:{s.get('telefonos_invalidos', 0):>7}  (valor original en telefono_raw / telefono_alt_raw)")
    add(f"Teléfonos con formato corregido:{s.get('telefonos_reformateados', 0):>7}")
    shared = _scalar(conn, "SELECT COUNT(*) FROM (SELECT telefono_id FROM solicitante_telefonos GROUP BY 1 HAVING COUNT(*) > 1)")
    add(f"Teléfonos compartidos por >1 solicitante: {shared}")
    multi_tel = _scalar(conn, "SELECT COUNT(*) FROM (SELECT solicitante_id FROM solicitante_telefonos GROUP BY 1 HAVING COUNT(*) > 1)")
    add(f"Solicitantes con >1 teléfono:  {multi_tel:>8}")
    for example in s.get("ejemplos_invalidos", {}).get("telefonos_invalidos", [])[:5]:
        add(f"    inválido -> {example}")

    add("\n-- Direcciones (estado + municipio + parroquia) " + "-" * 23)
    areas = _scalar(conn, "SELECT COUNT(*) FROM direcciones")
    with_area = _scalar(conn, "SELECT COUNT(*) FROM casos WHERE direccion_id IS NOT NULL")
    add(f"Direcciones únicas:            {areas:>8}  (para {with_area} casos con ubicación)")
    if areas:
        add(f"Casos por dirección (promedio):{with_area / areas:>8.1f}")
    add(f"Casos sin ubicación geográfica:{casos - with_area:>8}")
    add("Más frecuentes:")
    for descripcion, n in conn.execute(
        "SELECT d.descripcion, COUNT(*) n FROM casos c JOIN direcciones d ON d.id = c.direccion_id "
        "GROUP BY d.id ORDER BY n DESC, d.id LIMIT 5"
    ):
        add(f"   {n:>6}  {descripcion}")

    add("\n-- Fechas " + "-" * 62)
    add(f"Fechas inválidas -> NULL:      {s.get('fechas_invalidas', 0):>8}")
    low, high = (conn.execute("SELECT MIN(fecha), MAX(fecha) FROM casos").fetchone())
    add(f"Rango FECHA: {low} .. {high}")

    add("\n-- Nulos por columna " + "-" * 51)
    for table, columns in NULL_COLUMNS.items():
        for column in columns:
            nulls = _scalar(conn, f"SELECT COUNT(*) - COUNT({column}) FROM {table}")
            add(f"{table + '.' + column:<38}{nulls:>8}  {_pct(nulls, casos)}")

    add("\n-- Duplicados conservados (no se descartó ninguna fila) " + "-" * 15)
    groups = _scalar(conn, "SELECT COUNT(*) FROM (SELECT codigo_caso FROM casos WHERE codigo_caso IS NOT NULL GROUP BY 1 HAVING COUNT(*) > 1)")
    extra = _scalar(conn, "SELECT COALESCE(SUM(n - 1), 0) FROM (SELECT COUNT(*) n FROM casos WHERE codigo_caso IS NOT NULL GROUP BY codigo_caso HAVING n > 1)")
    add(f"Códigos de caso repetidos:     {groups:>8} códigos ({extra} filas adicionales)")
    t_groups = _scalar(conn, "SELECT COUNT(*) FROM (SELECT 1 FROM textos_limpios WHERE texto_entrada_modelo IS NOT NULL GROUP BY texto_entrada_modelo HAVING COUNT(*) > 1)")
    t_extra = _scalar(conn, "SELECT COALESCE(SUM(n - 1), 0) FROM (SELECT COUNT(*) n FROM textos_limpios WHERE texto_entrada_modelo IS NOT NULL GROUP BY texto_entrada_modelo HAVING n > 1)")
    add(f"Textos de entrada idénticos:   {t_groups:>8} textos ({t_extra} filas adicionales)")
    d_groups = _scalar(conn, "SELECT COUNT(*) FROM (SELECT 1 FROM casos WHERE direccion IS NOT NULL GROUP BY direccion HAVING COUNT(*) > 1)")
    add(f"Direcciones repetidas:         {d_groups:>8} direcciones")

    add("\n-- Ejemplos antes/después " + "-" * 46)
    for label, table, raw_col, clean_col in EXAMPLE_SOURCES:
        changed = _scalar(
            conn, f"SELECT COUNT(*) FROM {table} WHERE {raw_col} IS NOT NULL AND {raw_col} IS NOT {clean_col}"
        )
        substantive = f"{raw_col} IS NOT NULL AND TRIM({raw_col}) IS NOT {clean_col}"
        beyond_trim = _scalar(conn, f"SELECT COUNT(*) FROM {table} WHERE {substantive}")
        add(f"[{label}] filas modificadas: {changed} (más allá de recortar espacios en los extremos: {beyond_trim})")
        rows = conn.execute(
            f"SELECT {raw_col}, {clean_col} FROM {table} WHERE {substantive} "
            f"ORDER BY ABS(LENGTH({raw_col}) - COALESCE(LENGTH({clean_col}), 0)) DESC, 1 LIMIT ?",
            (examples,),
        ).fetchall()
        for before, after in rows:
            add(f"   antes:   {_short(before)}")
            add(f"   después: {_short(after)}")
    ejemplo = conn.execute(
        "SELECT texto_entrada_modelo, ubicacion_texto FROM textos_limpios WHERE texto_entrada_modelo IS NOT NULL LIMIT 1"
    ).fetchone()
    if ejemplo:
        add("\n[texto_entrada_modelo — ejemplo final]")
        add(ejemplo[0])
        add(f"[ubicacion_texto] {ejemplo[1]}")
    return "\n".join(out)
