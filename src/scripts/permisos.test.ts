import { test } from "node:test";
import assert from "node:assert/strict";
import {
  nivelDeCategoria,
  puedeVerCategoria,
  puedeEditarCategoria,
  puedeAprobarCategoria,
  esAdministrador,
  USUARIO_ADMIN_MOCK,
} from "./permisos.ts";
import type { Usuario } from "./permisos.ts";

const gestor: Usuario = {
  id: "u-2",
  nombre: "Gestora de Prueba",
  usuario: "gestora",
  correo: "gestora@sira.test",
  rol: "gestor",
  activo: true,
  accesoTodasCategorias: false,
  nivelGeneral: "sin-acceso",
  permisos: [
    { categoria: "Salud", nivel: "editar" },
    { categoria: "Infraestructura", nivel: "ver" },
  ],
};

test("el Administrador conserva acceso total aunque no tenga permisos listados", () => {
  assert.equal(nivelDeCategoria(USUARIO_ADMIN_MOCK, "Cualquiera"), "aprobar");
  assert.ok(puedeVerCategoria(USUARIO_ADMIN_MOCK, "Cualquiera"));
  assert.ok(puedeEditarCategoria(USUARIO_ADMIN_MOCK, "Cualquiera"));
  assert.ok(puedeAprobarCategoria(USUARIO_ADMIN_MOCK, "Cualquiera"));
  assert.ok(esAdministrador(USUARIO_ADMIN_MOCK));
});

test("'Todas las categorías' aplica el nivel general elegido", () => {
  const lectura: Usuario = { ...gestor, accesoTodasCategorias: true, nivelGeneral: "ver", permisos: [] };
  assert.ok(puedeVerCategoria(lectura, "Salud"));
  assert.ok(!puedeEditarCategoria(lectura, "Salud"));
  assert.ok(!puedeAprobarCategoria(lectura, "Salud"));
});

test("permiso por categoría con trim y sin importar mayúsculas", () => {
  assert.equal(nivelDeCategoria(gestor, " salud "), "editar");
  assert.equal(nivelDeCategoria(gestor, "SALUD"), "editar");
  assert.ok(puedeEditarCategoria(gestor, "Salud"));
  assert.ok(!puedeAprobarCategoria(gestor, "Salud"));
});

test("nivel 'ver' permite ver pero no editar ni aprobar", () => {
  assert.ok(puedeVerCategoria(gestor, "Infraestructura"));
  assert.ok(!puedeEditarCategoria(gestor, "Infraestructura"));
  assert.ok(!puedeAprobarCategoria(gestor, "Infraestructura"));
});

test("categoría sin permiso listado queda sin acceso", () => {
  assert.equal(nivelDeCategoria(gestor, "Educación"), "sin-acceso");
  assert.ok(!puedeVerCategoria(gestor, "Educación"));
});
