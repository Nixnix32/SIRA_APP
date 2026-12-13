/* ---------------------------------------------------------------------------
   Servicio de usuarios (mock tipado, listo para enchufar al backend).
   Hoy guarda el estado en memoria con datos de ejemplo; cada función es
   async y marca con "TODO backend" el punto exacto donde va el fetch real.
   Los tipos y las reglas de autorización viven en ./permisos (no se repiten
   acá): este módulo solo administra la lista y sus mutaciones.
   --------------------------------------------------------------------------- */

import type { NivelPermiso, PermisoCategoria, RolUsuario, Usuario } from "./permisos";
/* Los imports de VALORES entre scripts llevan extensión explícita: así los
   mismos módulos corren tanto en Vite (componentes) como en Node (tests). */
import { NIVEL_ETIQUETA, ROL_ETIQUETA } from "./permisos.ts";

export type { NivelPermiso, PermisoCategoria, RolUsuario, Usuario };
export { NIVEL_ETIQUETA, ROL_ETIQUETA };

/* Datos iniciales de ejemplo, coherentes con las categorías del mock
   (Subsidio, Reclamo, Denuncia, Certificación). */
let usuarios: Usuario[] = [
  {
    id: "u-1",
    nombre: "Administradora del Sistema",
    usuario: "admin",
    correo: "admin@sira.test",
    rol: "admin",
    activo: true,
    accesoTodasCategorias: true,
    nivelGeneral: "aprobar",
    permisos: [],
  },
  {
    id: "u-2",
    nombre: "Bruno Giménez",
    usuario: "bgimenez",
    correo: "bruno.gimenez@sira.test",
    rol: "gestor",
    activo: true,
    accesoTodasCategorias: false,
    nivelGeneral: "sin-acceso",
    permisos: [
      { categoria: "Subsidio", nivel: "editar" },
      { categoria: "Reclamo", nivel: "ver" },
    ],
  },
  {
    id: "u-3",
    nombre: "Carla Duarte",
    usuario: "cduarte",
    correo: "carla.duarte@sira.test",
    rol: "lectura",
    activo: true,
    accesoTodasCategorias: true,
    nivelGeneral: "ver",
    permisos: [],
  },
  {
    id: "u-4",
    nombre: "Diego Mansilla",
    usuario: "dmansilla",
    correo: "diego.mansilla@sira.test",
    rol: "gestor",
    activo: false,
    accesoTodasCategorias: false,
    nivelGeneral: "sin-acceso",
    permisos: [{ categoria: "Denuncia", nivel: "aprobar" }],
  },
];

const clonar = (usuario: Usuario): Usuario => ({ ...usuario, permisos: usuario.permisos.map((p) => ({ ...p })) });

function buscarIndice(id: string): number {
  const indice = usuarios.findIndex((usuario) => usuario.id === id);
  if (indice === -1) throw new Error(`No existe un usuario con id "${id}".`);
  return indice;
}

function validarRol(rol: RolUsuario): void {
  if (!(rol in ROL_ETIQUETA)) throw new Error(`Rol inválido: "${rol}".`);
}

function validarNivel(nivel: NivelPermiso): void {
  if (!(nivel in NIVEL_ETIQUETA)) throw new Error(`Nivel de permiso inválido: "${nivel}".`);
}

export async function listarUsuarios(): Promise<Usuario[]> {
  // TODO backend: GET /api/usuarios → mapear la respuesta al tipo Usuario.
  return usuarios.map(clonar);
}

/* Filtra por nombre, usuario o correo, sin importar mayúsculas ni espacios
   sobrantes. Término vacío devuelve la lista completa. */
export async function buscarUsuarios(termino: string): Promise<Usuario[]> {
  // TODO backend: GET /api/usuarios?q=<termino> (o filtrar client-side si la lista es chica).
  const consulta = termino.trim().toLowerCase();
  if (!consulta) return listarUsuarios();
  return usuarios
    .filter((usuario) =>
      [usuario.nombre, usuario.usuario, usuario.correo].some((campo) =>
        campo.toLowerCase().includes(consulta),
      ),
    )
    .map(clonar);
}

export async function getUsuario(id: string): Promise<Usuario> {
  // TODO backend: GET /api/usuarios/<id>
  return clonar(usuarios[buscarIndice(id)]);
}

export async function actualizarRol(id: string, rol: RolUsuario): Promise<Usuario> {
  // TODO backend: PATCH /api/usuarios/<id> { rol }
  validarRol(rol);
  const indice = buscarIndice(id);
  usuarios[indice] = { ...usuarios[indice], rol };
  return clonar(usuarios[indice]);
}

/* Configura el acceso global: "Todas las categorías" con un nivel general
   (ver / editar / aprobar), o acceso restringido por categoría. */
export async function actualizarAccesoCategorias(
  id: string,
  accesoTodasCategorias: boolean,
  nivelGeneral: NivelPermiso,
): Promise<Usuario> {
  // TODO backend: PATCH /api/usuarios/<id> { accesoTodasCategorias, nivelGeneral }
  validarNivel(nivelGeneral);
  const indice = buscarIndice(id);
  usuarios[indice] = { ...usuarios[indice], accesoTodasCategorias, nivelGeneral };
  return clonar(usuarios[indice]);
}

/* Define el permiso de una categoría: agrega o actualiza la entrada (nunca
   duplica la categoría); con nivel "sin-acceso" la quita de la lista. */
export async function actualizarPermisoCategoria(
  id: string,
  categoria: string,
  nivel: NivelPermiso,
): Promise<Usuario> {
  // TODO backend: PUT /api/usuarios/<id>/permisos/<categoria> { nivel }
  validarNivel(nivel);
  const nombre = categoria.trim();
  if (!nombre) throw new Error("La categoría no puede estar vacía.");
  const indice = buscarIndice(id);
  const usuario = usuarios[indice];
  const resto = usuario.permisos.filter((p) => p.categoria.trim().toLowerCase() !== nombre.toLowerCase());
  const permisos = nivel === "sin-acceso" ? resto : [...resto, { categoria: nombre, nivel }];
  usuarios[indice] = { ...usuario, permisos };
  return clonar(usuarios[indice]);
}
