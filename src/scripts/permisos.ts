/* ---------------------------------------------------------------------------
   Modelo de usuarios, roles y permisos por categoría. Funciones PURAS de
   autorización: las consumen la vista de Categorías (restringir acciones), la
   navbar (mostrar "Gestión de Usuarios" solo a administración) y la página de
   Gestión de Usuarios. La lista editable de usuarios vive en
   usuarios-service.ts; aquí solo hay tipos, chequeos y el usuario actual
   mock mientras el backend no exista.
   --------------------------------------------------------------------------- */

export type RolUsuario = "admin" | "gestor" | "lectura";

/* Jerarquía de permiso sobre una categoría: cada nivel incluye al anterior. */
export type NivelPermiso = "sin-acceso" | "ver" | "editar" | "aprobar";

export const ROL_ETIQUETA: Record<RolUsuario, string> = {
  admin: "Administrador",
  gestor: "Gestor/Operador",
  lectura: "Solo lectura",
};

export const NIVEL_ETIQUETA: Record<NivelPermiso, string> = {
  "sin-acceso": "Sin acceso",
  ver: "Ver casos",
  editar: "Editar / cambiar estatus",
  aprobar: "Aprobar / declinar",
};

const PESO_NIVEL: Record<NivelPermiso, number> = {
  "sin-acceso": 0,
  ver: 1,
  editar: 2,
  aprobar: 3,
};

export interface PermisoCategoria {
  /** Nombre de la categoría tal cual viene en los datos (se compara con trim). */
  categoria: string;
  nivel: NivelPermiso;
}

export interface Usuario {
  id: string;
  nombre: string;
  usuario: string;
  correo: string;
  rol: RolUsuario;
  activo: boolean;
  /** true: accede a todas las categorías con `nivelGeneral`. */
  accesoTodasCategorias: boolean;
  /** Nivel aplicado a todas las categorías cuando `accesoTodasCategorias`. */
  nivelGeneral: NivelPermiso;
  /** Permisos por categoría cuando el acceso no es global. */
  permisos: PermisoCategoria[];
}

export function esAdministrador(usuario: Usuario): boolean {
  return usuario.rol === "admin";
}

/* Nivel efectivo del usuario sobre una categoría. El Administrador siempre
   tiene acceso total ("aprobar"); el resto depende de su configuración. */
export function nivelDeCategoria(usuario: Usuario, categoria: string): NivelPermiso {
  if (esAdministrador(usuario)) return "aprobar";
  if (usuario.accesoTodasCategorias) return usuario.nivelGeneral;
  const objetivo = categoria.trim().toLowerCase();
  const permiso = usuario.permisos.find((p) => p.categoria.trim().toLowerCase() === objetivo);
  return permiso?.nivel ?? "sin-acceso";
}

export function puedeVerCategoria(usuario: Usuario, categoria: string): boolean {
  return PESO_NIVEL[nivelDeCategoria(usuario, categoria)] >= PESO_NIVEL.ver;
}

export function puedeEditarCategoria(usuario: Usuario, categoria: string): boolean {
  return PESO_NIVEL[nivelDeCategoria(usuario, categoria)] >= PESO_NIVEL.editar;
}

export function puedeAprobarCategoria(usuario: Usuario, categoria: string): boolean {
  return PESO_NIVEL[nivelDeCategoria(usuario, categoria)] >= PESO_NIVEL.aprobar;
}

/* --------------------------------------------------------------------------
   Usuario actual (mock). Mientras no haya auth real, la sesión es de un
   Administrador: así la navbar muestra "Gestión de Usuarios" y las vistas
   no restringen nada en la demo. Cuando el backend exista, aquí se lee la
   sesión real (mismo storage key que dejará el login).
   -------------------------------------------------------------------------- */

export const USUARIO_ACTUAL_STORAGE_KEY = "sira:usuario-actual";

export const USUARIO_ADMIN_MOCK: Usuario = {
  id: "u-1",
  nombre: "Administradora del Sistema",
  usuario: "admin",
  correo: "admin@sira.test",
  rol: "admin",
  activo: true,
  accesoTodasCategorias: true,
  nivelGeneral: "aprobar",
  permisos: [],
};

/* Devuelve el usuario de la sesión actual; sin sesión guardada, el admin
   mock. Nunca revienta: storage inaccesible o JSON corrupto → admin mock. */
export function getUsuarioActual(): Usuario {
  try {
    if (typeof sessionStorage === "undefined") return USUARIO_ADMIN_MOCK;
    const crudo = sessionStorage.getItem(USUARIO_ACTUAL_STORAGE_KEY);
    if (!crudo) return USUARIO_ADMIN_MOCK;
    const parsed: unknown = JSON.parse(crudo);
    if (typeof parsed === "object" && parsed !== null && "rol" in parsed) {
      return parsed as Usuario;
    }
    return USUARIO_ADMIN_MOCK;
  } catch {
    return USUARIO_ADMIN_MOCK;
  }
}

/* Sobrescribe el usuario actual (lo usará el login real y las pantallas de
   administración al cambiar de usuario en la demo). */
export function setUsuarioActual(usuario: Usuario): void {
  try {
    if (typeof sessionStorage === "undefined") return;
    sessionStorage.setItem(USUARIO_ACTUAL_STORAGE_KEY, JSON.stringify(usuario));
  } catch {
    /* Storage lleno o bloqueado: la sesión sigue siendo la mock. */
  }
}
