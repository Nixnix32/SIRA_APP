/* ---------------------------------------------------------------------------
   Contrato de datos del dashboard (ver public/mock/README.md).
   Hoy los datos salen de /mock/dashboard.json; cuando el backend exista solo
   cambia DASHBOARD_DATA_URL y el método (POST con el archivo). El shape se
   mantiene: los componentes no se tocan.
   --------------------------------------------------------------------------- */

export interface DashboardFuente {
  archivo: string;
  registros: number;
  procesadoEn: string;
}

export interface DashboardStat {
  id: string;
  etiqueta: string;
  valor: number | string;
  detalle?: string;
}

export interface DashboardColumna {
  id: string;
  etiqueta: string;
  tipo?: "texto" | "numero" | "estado";
}

export type DashboardFila = Record<string, string | number>;

export interface DashboardTabla {
  id: string;
  titulo: string;
  columnas: DashboardColumna[];
  filas: DashboardFila[];
}

export interface DashboardCategoria {
  etiqueta: string;
  valor: number;
}

export interface DashboardData {
  fuente: DashboardFuente;
  resumen: DashboardStat[];
  tablas: DashboardTabla[];
  /* Distribución por categoría para la gráfica. Opcional: si no viene, el
     front la deriva agrupando la columna "categoria" de la primera tabla. */
  categorias?: DashboardCategoria[];
}

/* Evento con el que el banner (carga de archivo) avisa al dashboard que
   hay datos nuevos. */
export const DASHBOARD_DATA_EVENT = "sira:dashboard-data";

export const DASHBOARD_DATA_URL = "/mock/dashboard.json";

export async function loadDashboardData(url: string = DASHBOARD_DATA_URL): Promise<DashboardData> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`No se pudieron obtener los datos (HTTP ${response.status}).`);
  }
  const data: unknown = await response.json();
  if (!isDashboardData(data)) {
    throw new Error("La respuesta no respeta el contrato del dashboard (faltan 'resumen' o 'tablas').");
  }
  return data;
}

/* Guard mínimo de forma: el detalle por columna/fila se tolera en render
   (valores faltantes se muestran como "—"), pero sin estos arrays no hay nada
   que mostrar y conviene fallar fuerte. */
function isDashboardData(value: unknown): value is DashboardData {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return Array.isArray(candidate.resumen) && Array.isArray(candidate.tablas);
}

export function dispatchDashboardData(data: DashboardData): void {
  persistDashboardData(data);
  window.dispatchEvent(new CustomEvent<DashboardData>(DASHBOARD_DATA_EVENT, { detail: data }));
}

/* ---------------------------------------------------------------------------
   Store compartido entre páginas: la última data publicada queda en
   sessionStorage para que /categorias, /gestion y demás vistas trabajen con
   los mismos datos cargados en el dashboard. Toda escritura pasa por aquí
   (única puerta: no guardar la data del dashboard en otro lado).
   --------------------------------------------------------------------------- */

export const DASHBOARD_STORAGE_KEY = "sira:dashboard-data";

export function persistDashboardData(data: DashboardData): void {
  try {
    if (typeof sessionStorage === "undefined") return;
    sessionStorage.setItem(DASHBOARD_STORAGE_KEY, JSON.stringify(data));
  } catch {
    /* Storage lleno o bloqueado: la página actual ya recibió el evento. */
  }
}

/* Última data publicada en la sesión; null si no hay o está corrupta. */
export function loadStoredDashboardData(): DashboardData | null {
  try {
    if (typeof sessionStorage === "undefined") return null;
    const crudo = sessionStorage.getItem(DASHBOARD_STORAGE_KEY);
    if (!crudo) return null;
    const parsed: unknown = JSON.parse(crudo);
    return isDashboardData(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function onDashboardData(handler: (data: DashboardData) => void): void {
  window.addEventListener(DASHBOARD_DATA_EVENT, (event) => {
    handler((event as CustomEvent<DashboardData>).detail);
  });
}
