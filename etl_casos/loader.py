"""Excel -> SQLite loader: batched, single-transaction, resumable-by-design (all or nothing)."""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

from . import cleaning as cl
from .errors import LoadError
from .excel_reader import ExcelSheet
from .schema import SCHEMA_VERSION, connect, create_schema

log = logging.getLogger("etl_casos")

MAX_EXAMPLES = 10


@dataclass
class LoadStats:
    archivo: str = ""
    hoja: str = ""
    carga_id: Optional[int] = None
    filas_leidas: int = 0
    filas_vacias: int = 0
    filas_cargadas: int = 0
    cedulas_vacias: int = 0
    cedulas_invalidas: int = 0
    telefonos_invalidos: int = 0
    telefonos_reformateados: int = 0
    fechas_invalidas: int = 0
    columnas_detectadas: list[str] = field(default_factory=list)
    columnas_ausentes: list[str] = field(default_factory=list)
    ejemplos_invalidos: dict[str, list[str]] = field(default_factory=dict)

    def note_invalid(self, kind: str, row_number: int, value: Any) -> None:
        bucket = self.ejemplos_invalidos.setdefault(kind, [])
        if len(bucket) < MAX_EXAMPLES:
            bucket.append(f"fila {row_number}: {value!r}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ------------------------------------------------------------------ row processing
def process_row(row_number: int, raw: dict[str, Any], stats: LoadStats) -> dict[str, Any]:
    """Clean one source row. Pure apart from updating ``stats`` counters."""
    cedula_raw = cl.raw_text(raw.get("cedula"))
    cedula = cl.normalize_cedula(raw.get("cedula"))
    if cedula_raw is None:
        stats.cedulas_vacias += 1
    elif cedula is None:
        stats.cedulas_invalidas += 1
        stats.note_invalid("cedulas_invalidas", row_number, cedula_raw)

    phones: dict[str, list[str]] = {}
    for role, key in (("principal", "telefono"), ("alterno", "telefono_alt")):
        valid, invalid = cl.extract_phones(raw.get(key))
        phones[role] = valid
        for bad in invalid:
            stats.telefonos_invalidos += 1
            stats.note_invalid("telefonos_invalidos", row_number, bad)
        text = cl.raw_text(raw.get(key))
        if text is not None and len(valid) == 1 and not invalid and text.strip() != valid[0]:
            stats.telefonos_reformateados += 1

    dates = {}
    for key in ("fecha", "fecha_estatus"):
        dates[key] = cl.parse_excel_date(raw.get(key))
        if dates[key] is None and cl.raw_text(raw.get(key)) is not None:
            stats.fechas_invalidas += 1
            stats.note_invalid("fechas_invalidas", row_number, raw.get(key))

    direccion = cl.normalize_address(raw.get("direccion"))
    geo = {k: cl.normalize_geo(raw.get(k)) for k in ("estado", "municipio", "parroquia")}
    asunto = cl.clean_free_text(raw.get("asunto"))
    descripcion = cl.clean_free_text(raw.get("descrip"))

    return {
        "fila_excel": row_number,
        "codigo_caso": cl.normalize_code(raw.get("codigo_caso")),
        "cedula": cedula,
        "cedula_raw": cedula_raw,
        "denunciante": cl.normalize_name(raw.get("denunciante")),
        "denunciante_raw": cl.raw_text(raw.get("denunciante")),
        "telefono_raw": cl.raw_text(raw.get("telefono")),
        "telefono_alt_raw": cl.raw_text(raw.get("telefono_alt")),
        "phones": phones,
        "area": (geo["estado"], geo["municipio"], geo["parroquia"]),
        "direccion": direccion,
        "direccion_raw": cl.raw_text(raw.get("direccion")),
        "estatus": cl.normalize_upper(raw.get("estatus")),
        "fecha": dates["fecha"],
        "fecha_estatus": dates["fecha_estatus"],
        "asunto_raw": cl.raw_text(raw.get("asunto")),
        "descripcion_raw": cl.raw_text(raw.get("descrip")),
        "asunto_limpio": asunto,
        "descripcion_limpia": descripcion,
        "texto_entrada_modelo": cl.build_model_text(asunto, descripcion),
        "ubicacion_texto": cl.build_location_text(direccion, geo["parroquia"], geo["municipio"], geo["estado"]),
    }


def _is_blank_row(raw: dict[str, Any]) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in raw.values())


# ------------------------------------------------------------------ DB writer
class _BatchWriter:
    """Resolves surrogate ids in memory and writes each batch with ``executemany``."""

    CASO_COLS = (
        "id", "carga_id", "fila_excel", "codigo_caso", "solicitante_id", "cedula_raw", "denunciante",
        "denunciante_raw", "telefono_raw", "telefono_alt_raw", "direccion_id", "direccion", "direccion_raw",
        "estatus", "fecha", "fecha_estatus",
    )
    TEXT_COLS = (
        "caso_id", "asunto_raw", "descripcion_raw", "asunto_limpio", "descripcion_limpia",
        "texto_entrada_modelo", "ubicacion_texto",
    )

    def __init__(self, conn: sqlite3.Connection, carga_id: int):
        self.conn, self.carga_id = conn, carga_id
        self.solicitantes: dict[str, int] = {}
        self.sin_nombre: set[int] = set()
        self.telefonos: dict[str, int] = {}
        self.areas: dict[tuple, int] = {}
        self.next_area = self._max_id("direcciones")
        self.next_sol = self._max_id("solicitantes")
        self.next_tel = self._max_id("telefonos")
        self.next_caso = self._max_id("casos")
        for sid, cedula, has_name in conn.execute("SELECT id, cedula, nombre IS NOT NULL FROM solicitantes"):
            self.solicitantes[cedula] = sid
            if not has_name:
                self.sin_nombre.add(sid)
        self.telefonos.update((n, i) for i, n in conn.execute("SELECT id, numero FROM telefonos"))
        self.areas.update(
            ((e, m, p), i) for i, e, m, p in conn.execute("SELECT id, estado, municipio, parroquia FROM direcciones")
        )
        self._links_seen: set[tuple[int, int]] = set()

    def _max_id(self, table: str) -> int:
        return self.conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]

    def write(self, batch: list[dict[str, Any]]) -> None:
        new_sol, name_updates, new_tel, new_area = [], [], [], []
        casos, caso_tel, sol_tel, textos = [], [], [], []
        for row in batch:
            sid = None
            if row["cedula"]:
                sid = self.solicitantes.get(row["cedula"])
                if sid is None:
                    self.next_sol += 1
                    sid = self.solicitantes[row["cedula"]] = self.next_sol
                    tipo, numero = row["cedula"].split("-", 1)
                    new_sol.append((sid, row["cedula"], tipo, numero, row["denunciante"]))
                    if row["denunciante"] is None:
                        self.sin_nombre.add(sid)
                elif sid in self.sin_nombre and row["denunciante"]:
                    name_updates.append((row["denunciante"], sid))
                    self.sin_nombre.discard(sid)

            area_id = None
            if any(row["area"]):
                area_id = self.areas.get(row["area"])
                if area_id is None:
                    self.next_area += 1
                    area_id = self.areas[row["area"]] = self.next_area
                    estado, municipio, parroquia = row["area"]
                    new_area.append((
                        area_id, estado, municipio, parroquia,
                        cl.build_location_text(None, parroquia, municipio, estado),
                    ))

            self.next_caso += 1
            caso_id = self.next_caso
            values = {"solicitante_id": sid, "direccion_id": area_id}
            casos.append((caso_id, self.carga_id) + tuple(
                values[col] if col in values else row[col] for col in self.CASO_COLS[2:]
            ))
            textos.append((caso_id,) + tuple(row[col] for col in self.TEXT_COLS[1:]))

            linked: set[int] = set()
            for role in ("principal", "alterno"):
                for number in row["phones"][role]:
                    tid = self.telefonos.get(number)
                    if tid is None:
                        self.next_tel += 1
                        tid = self.telefonos[number] = self.next_tel
                        new_tel.append((tid, number, cl.phone_local_format(number)))
                    if tid in linked:
                        continue
                    linked.add(tid)
                    caso_tel.append((caso_id, tid, role))
                    if sid is not None and (sid, tid) not in self._links_seen:
                        self._links_seen.add((sid, tid))
                        sol_tel.append((sid, tid))

        c = self.conn
        c.executemany("INSERT INTO solicitantes (id, cedula, tipo_documento, numero_documento, nombre) VALUES (?,?,?,?,?)", new_sol)
        c.executemany("UPDATE solicitantes SET nombre = ? WHERE id = ?", name_updates)
        c.executemany("INSERT INTO telefonos (id, numero, numero_local) VALUES (?,?,?)", new_tel)
        c.executemany(
            "INSERT INTO direcciones (id, estado, municipio, parroquia, descripcion) VALUES (?,?,?,?,?)", new_area
        )
        c.executemany(
            f"INSERT INTO casos ({', '.join(self.CASO_COLS)}) VALUES ({', '.join('?' * len(self.CASO_COLS))})", casos
        )
        c.executemany("INSERT INTO caso_telefonos (caso_id, telefono_id, rol) VALUES (?,?,?)", caso_tel)
        c.executemany("INSERT OR IGNORE INTO solicitante_telefonos (solicitante_id, telefono_id) VALUES (?,?)", sol_tel)
        c.executemany(
            f"INSERT INTO textos_limpios ({', '.join(self.TEXT_COLS)}) VALUES ({', '.join('?' * len(self.TEXT_COLS))})",
            textos,
        )


# ------------------------------------------------------------------ public API
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remove_db_files(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)


def _batches(items: Iterator[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    batch: list[dict[str, Any]] = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def load_excel(
    xlsx_path: str | Path,
    db_path: str | Path,
    sheet: str = "Hoja1",
    batch_size: int = 2000,
    replace: bool = False,
    force: bool = False,
) -> LoadStats:
    """Load ``sheet`` into SQLite inside ONE transaction (``COMMIT`` on success, ``ROLLBACK`` on error).

    * ``replace``: delete the database first.
    * ``force``: allow loading a file/sheet whose SHA-256 was already loaded (rows are appended).
    """
    xlsx_path, db_path = Path(xlsx_path), Path(db_path)
    if batch_size < 1:
        raise LoadError("batch_size debe ser >= 1")
    if replace:
        _remove_db_files(db_path)

    stats = LoadStats(archivo=xlsx_path.name, hoja=sheet)
    with ExcelSheet(xlsx_path, sheet) as source:
        stats.columnas_detectadas = source.columnas_detectadas
        stats.columnas_ausentes = source.columnas_ausentes
        digest = _sha256(xlsx_path)

        conn = connect(str(db_path))
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise LoadError(
                    f"{db_path} usa el esquema v{version} y esta versión escribe v{SCHEMA_VERSION}. "
                    "Use --reemplazar para recrear la base."
                )
            create_schema(conn)
            if not force and conn.execute(
                "SELECT 1 FROM cargas WHERE sha256 = ? AND hoja = ?", (digest, sheet)
            ).fetchone():
                raise LoadError(
                    f"'{xlsx_path.name}' (hoja '{sheet}') ya fue cargado en {db_path}. "
                    "Use --reemplazar para recrear la base o --forzar para añadir de nuevo."
                )

            conn.execute("BEGIN IMMEDIATE")
            try:
                started = datetime.now().isoformat(timespec="seconds")
                carga_id = conn.execute(
                    "INSERT INTO cargas (archivo, sha256, hoja, iniciada_en) VALUES (?,?,?,?)",
                    (xlsx_path.name, digest, sheet, started),
                ).lastrowid
                stats.carga_id = carga_id
                writer = _BatchWriter(conn, carga_id)

                def cleaned_rows() -> Iterator[dict[str, Any]]:
                    for number, raw in source.rows():
                        stats.filas_leidas += 1
                        if _is_blank_row(raw):
                            stats.filas_vacias += 1
                            continue
                        yield process_row(number, raw, stats)

                for batch in _batches(cleaned_rows(), batch_size):
                    writer.write(batch)
                    stats.filas_cargadas += len(batch)
                    log.info("filas cargadas: %d", stats.filas_cargadas)

                conn.execute(
                    "UPDATE cargas SET finalizada_en = ?, filas_leidas = ?, filas_cargadas = ?, resumen_json = ? "
                    "WHERE id = ?",
                    (
                        datetime.now().isoformat(timespec="seconds"),
                        stats.filas_leidas,
                        stats.filas_cargadas,
                        json.dumps(stats.to_dict(), ensure_ascii=False),
                        carga_id,
                    ),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                log.error("Carga abortada: ROLLBACK ejecutado")
                raise
            conn.execute("PRAGMA optimize")
        finally:
            conn.close()
    log.info("Carga completa: %s", stats.to_dict())
    return stats
