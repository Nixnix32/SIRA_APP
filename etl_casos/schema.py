"""SQLite schema: normalized tables, foreign keys, indexes and a model-facing view."""
from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 2

DDL = """
CREATE TABLE IF NOT EXISTS cargas (
    id              INTEGER PRIMARY KEY,
    archivo         TEXT    NOT NULL,
    sha256          TEXT    NOT NULL,
    hoja            TEXT    NOT NULL,
    iniciada_en     TEXT    NOT NULL,
    finalizada_en   TEXT,
    filas_leidas    INTEGER,
    filas_cargadas  INTEGER,
    resumen_json    TEXT
);
CREATE INDEX IF NOT EXISTS ix_cargas_sha_hoja ON cargas (sha256, hoja);

CREATE TABLE IF NOT EXISTS solicitantes (
    id               INTEGER PRIMARY KEY,
    cedula           TEXT NOT NULL UNIQUE,          -- canonical: V-4549082
    tipo_documento   TEXT NOT NULL,                 -- V, E, J, G, P, C
    numero_documento TEXT NOT NULL,
    nombre           TEXT                           -- first non-empty cleaned name seen
);

CREATE TABLE IF NOT EXISTS telefonos (
    id            INTEGER PRIMARY KEY,
    numero        TEXT NOT NULL UNIQUE,             -- digits only: 584124455564
    numero_local  TEXT NOT NULL                     -- 0412-4455564
);

CREATE TABLE IF NOT EXISTS solicitante_telefonos (
    solicitante_id INTEGER NOT NULL REFERENCES solicitantes (id) ON DELETE CASCADE,
    telefono_id    INTEGER NOT NULL REFERENCES telefonos (id)    ON DELETE CASCADE,
    PRIMARY KEY (solicitante_id, telefono_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_soltel_telefono ON solicitante_telefonos (telefono_id);

-- One row per distinct (estado, municipio, parroquia). The free-text address stays in casos.
CREATE TABLE IF NOT EXISTS direcciones (
    id          INTEGER PRIMARY KEY,
    estado      TEXT,
    municipio   TEXT,
    parroquia   TEXT,
    descripcion TEXT NOT NULL                       -- "Parroquia X, Municipio Y, Estado Z"
);
-- COALESCE makes the uniqueness hold even when a part is NULL.
CREATE UNIQUE INDEX IF NOT EXISTS ux_direcciones_area
    ON direcciones (COALESCE(estado, ''), COALESCE(municipio, ''), COALESCE(parroquia, ''));

CREATE TABLE IF NOT EXISTS casos (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    carga_id            INTEGER NOT NULL REFERENCES cargas (id) ON DELETE CASCADE,
    fila_excel          INTEGER NOT NULL,           -- 1-based row in the source sheet
    codigo_caso         TEXT,                       -- NOT unique: resends are kept
    solicitante_id      INTEGER REFERENCES solicitantes (id),
    cedula_raw          TEXT,
    denunciante         TEXT,
    denunciante_raw     TEXT,
    telefono_raw        TEXT,
    telefono_alt_raw    TEXT,
    direccion_id        INTEGER REFERENCES direcciones (id),
    direccion           TEXT,                       -- free-text address typed by the requester (cleaned)
    direccion_raw       TEXT,
    estatus             TEXT,
    fecha               TEXT,                       -- ISO-8601 'YYYY-MM-DD HH:MM:SS'
    fecha_estatus       TEXT
);
CREATE INDEX IF NOT EXISTS ix_casos_codigo      ON casos (codigo_caso);
CREATE INDEX IF NOT EXISTS ix_casos_solicitante ON casos (solicitante_id);
CREATE INDEX IF NOT EXISTS ix_casos_carga       ON casos (carga_id);
CREATE INDEX IF NOT EXISTS ix_casos_estatus     ON casos (estatus);
CREATE INDEX IF NOT EXISTS ix_casos_fecha       ON casos (fecha);
CREATE INDEX IF NOT EXISTS ix_casos_direccion   ON casos (direccion_id);

CREATE TABLE IF NOT EXISTS caso_telefonos (
    caso_id     INTEGER NOT NULL REFERENCES casos (id)     ON DELETE CASCADE,
    telefono_id INTEGER NOT NULL REFERENCES telefonos (id) ON DELETE CASCADE,
    rol         TEXT    NOT NULL CHECK (rol IN ('principal', 'alterno')),
    PRIMARY KEY (caso_id, telefono_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_casotel_telefono ON caso_telefonos (telefono_id);

CREATE TABLE IF NOT EXISTS textos_limpios (
    caso_id              INTEGER PRIMARY KEY REFERENCES casos (id) ON DELETE CASCADE,
    asunto_raw           TEXT,
    descripcion_raw      TEXT,
    asunto_limpio        TEXT,
    descripcion_limpia   TEXT,
    texto_entrada_modelo TEXT,                      -- ready-to-use LLM input
    ubicacion_texto      TEXT                       -- one readable location line
);

CREATE VIEW IF NOT EXISTS v_casos_modelo AS
SELECT c.id AS caso_id,
       c.codigo_caso,
       c.fecha,
       c.estatus,
       d.estado, d.municipio, d.parroquia,
       t.texto_entrada_modelo,
       t.ubicacion_texto
FROM casos c
JOIN textos_limpios t ON t.caso_id = c.id
LEFT JOIN direcciones d ON d.id = c.direccion_id;
"""


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection in manual-transaction mode with the required PRAGMAs."""
    conn = sqlite3.connect(db_path, isolation_level=None)  # explicit BEGIN/COMMIT/ROLLBACK
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(DDL)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
