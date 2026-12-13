/* ---------------------------------------------------------------------------
   Helpers de casos y categorías: UNA sola fuente de verdad para leer las
   filas que llegan del backend (columnas reales del Excel) y agruparlas por
   categoría. Los usan la gráfica del dashboard, la vista de Categorías y el
   detalle de casos. Funciones puras: sin DOM, sin storage, sin red.
   --------------------------------------------------------------------------- */

import type { DashboardCategoria, DashboardData, DashboardFila } from "./dashboard-data";

/* Columna de agrupación en las filas del Excel/backend. */
export const CAMPO_CATEGORIA = "CATEGORIA";

/* Campos del detalle expandido de un caso, en el orden en que se muestran.
   `campo` es el nombre real de la columna en el Excel/backend. */
export interface CampoDetalle {
  campo: string;
  etiqueta: string;
  tipo?: "texto" | "fecha";
}

export const CASO_CAMPOS_RESUMEN: readonly CampoDetalle[] = [
  { campo: "ID", etiqueta: "ID" },
  { campo: "ESTATUS", etiqueta: "Estatus" },
  { campo: "DENUNCIANTE", etiqueta: "Denunciante" },
  { campo: "CEDULA", etiqueta: "Cédula" },
];

export const CASO_CAMPOS_DETALLE: readonly CampoDetalle[] = [
  { campo: "ID", etiqueta: "ID" },
  { campo: "CODIGO CASO", etiqueta: "Número de caso" },
  { campo: "CEDULA", etiqueta: "Cédula" },
  { campo: "TELEFONO", etiqueta: "Teléfono" },
  { campo: "DIRECCION", etiqueta: "Dirección" },
  { campo: "DENUNCIANTE", etiqueta: "Denunciante" },
  { campo: "TELEFONO ALT.", etiqueta: "Teléfono alternativo" },
  { campo: "FECHA", etiqueta: "Fecha de solicitud", tipo: "fecha" },
  { campo: "ESTATUS", etiqueta: "Estatus" },
  { campo: "Asunto", etiqueta: "Asunto" },
  { campo: "DESCRIP", etiqueta: "Descripción" },
];

/* Lee un campo de la fila por nombre exacto de columna; tolera claves con
   espacios sobrantes ("CEDULA ") y devuelve el valor recortado ("" si falta). */
export function leerCampo(fila: DashboardFila, campo: string): string {
  const directo = fila[campo];
  if (directo !== undefined && directo !== null) return String(directo).trim();
  for (const clave of Object.keys(fila)) {
    if (clave.trim() === campo) {
      const valor = fila[clave];
      return valor === undefined || valor === null ? "" : String(valor).trim();
    }
  }
  return "";
}

/* Campos vacíos se muestran con un guion. */
export function textoGuion(valor: string): string {
  const texto = valor.trim();
  return texto === "" ? "—" : texto;
}

/* Fechas: serial de Excel (días desde 1899-12-30), ISO 8601, dd/mm/aaaa o
   texto libre. Siempre devuelve algo legible; vacío → "—". */
export function formatearFecha(valor: string): string {
  const texto = String(valor ?? "").trim();
  if (!texto) return "—";

  const formato = (dia: number, mes: number, anio: number): string =>
    `${String(dia).padStart(2, "0")}/${String(mes).padStart(2, "0")}/${anio}`;

  // Serial de Excel: número puro dentro del rango plausible de fechas.
  if (/^\d+(\.\d+)?$/.test(texto)) {
    const serial = Number(texto);
    if (serial > 0 && serial < 60000) {
      const fecha = new Date(Date.UTC(1899, 11, 30) + Math.round(serial * 86400000));
      return formato(fecha.getUTCDate(), fecha.getUTCMonth() + 1, fecha.getUTCFullYear());
    }
    return texto;
  }

  // ISO 8601: se formatea la parte de fecha tal cual (sin corrimiento de zona).
  const iso = /^(\d{4})-(\d{2})-(\d{2})/.exec(texto);
  if (iso) return formato(Number(iso[3]), Number(iso[2]), Number(iso[1]));

  // dd/mm/aaaa o dd-mm-aaaa ya legible: se normaliza el relleno con ceros.
  const dmy = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4})/.exec(texto);
  if (dmy) return formato(Number(dmy[1]), Number(dmy[2]), Number(dmy[3]));

  const parsed = new Date(texto);
  if (!Number.isNaN(parsed.getTime())) {
    return formato(parsed.getUTCDate(), parsed.getUTCMonth() + 1, parsed.getUTCFullYear());
  }
  return texto;
}

/* Fallback cuando el backend no manda `categorias`: agrupa la primera tabla
   por la columna de categoría (CATEGORIA en las filas, o la columna cuyo
   id/etiqueta diga "categoría", como hacía la gráfica original). */
function derivarCategoriasDeTabla(data: DashboardData): DashboardCategoria[] {
  const tabla = data.tablas[0];
  if (!tabla) return [];

  const columna = tabla.columnas.find(
    (c) => c.id.trim().toLowerCase() === "categoria" || c.etiqueta.toLowerCase().includes("categor"),
  );

  const cuentas = new Map<string, number>();
  for (const fila of tabla.filas) {
    const valor = (columna ? leerCampo(fila, columna.id) : leerCampo(fila, CAMPO_CATEGORIA)).trim();
    if (!valor) continue;
    cuentas.set(valor, (cuentas.get(valor) ?? 0) + 1);
  }
  return [...cuentas.entries()].map(([etiqueta, valor]) => ({ etiqueta, valor }));
}

/* Categorías listas para render: nombres con trim, duplicados fusionados,
   sin entradas vacías ni en cero, ordenadas de mayor a menor. Tolera una
   sola categoría y lista vacía (devuelve []). */
export function obtenerCategorias(data: DashboardData): DashboardCategoria[] {
  const fuente = data.categorias && data.categorias.length > 0 ? data.categorias : derivarCategoriasDeTabla(data);

  const acumuladas = new Map<string, number>();
  for (const categoria of fuente) {
    const etiqueta = String(categoria.etiqueta ?? "").trim();
    if (!etiqueta) continue;
    const valor = Number(categoria.valor) || 0;
    if (valor <= 0) continue;
    acumuladas.set(etiqueta, (acumuladas.get(etiqueta) ?? 0) + valor);
  }

  return [...acumuladas.entries()]
    .map(([etiqueta, valor]) => ({ etiqueta, valor }))
    .sort((a, b) => b.valor - a.valor);
}

/* Filas de la primera tabla que pertenecen a la categoría pedida
   (comparación con trim y sin distinción de mayúsculas). */
export function obtenerCasosPorCategoria(data: DashboardData, categoria: string): DashboardFila[] {
  const objetivo = categoria.trim().toLowerCase();
  if (!objetivo) return [];
  const tabla = data.tablas[0];
  if (!tabla) return [];
  return tabla.filas.filter((fila) => leerCampo(fila, CAMPO_CATEGORIA).toLowerCase() === objetivo);
}

/* "3 casos" / "1 caso": etiqueta de conteo con plural correcto. */
export function conteoCasos(total: number): string {
  return `${total} ${total === 1 ? "caso" : "casos"}`;
}
