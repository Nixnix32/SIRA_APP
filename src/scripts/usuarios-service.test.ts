import { test } from "node:test";
import assert from "node:assert/strict";
import {
  listarUsuarios,
  buscarUsuarios,
  getUsuario,
  actualizarRol,
  actualizarAccesoCategorias,
  actualizarPermisoCategoria,
} from "./usuarios-service.ts";

test("listarUsuarios devuelve los usuarios de ejemplo", async () => {
  const usuarios = await listarUsuarios();
  assert.ok(usuarios.length >= 4);
  assert.ok(usuarios.some((u) => u.rol === "admin"));
});

test("buscarUsuarios filtra por nombre, usuario o correo sin importar mayúsculas", async () => {
  const porNombre = await buscarUsuarios("bruno");
  assert.equal(porNombre.length, 1);
  assert.equal(porNombre[0].usuario, "bgimenez");
  const porCorreo = await buscarUsuarios("SIRA.TEST");
  assert.ok(porCorreo.length >= 4);
  const sinResultado = await buscarUsuarios("nadie-en-particular");
  assert.equal(sinResultado.length, 0);
  const vacio = await buscarUsuarios("   ");
  assert.equal(vacio.length, (await listarUsuarios()).length);
});

test("actualizarRol cambia el rol general del usuario", async () => {
  const actualizado = await actualizarRol("u-3", "gestor");
  assert.equal(actualizado.rol, "gestor");
  assert.equal((await getUsuario("u-3")).rol, "gestor");
});

test("actualizarRol rechaza un rol inválido o un id inexistente", async () => {
  await assert.rejects(() => actualizarRol("u-3", "superadmin" as never));
  await assert.rejects(() => actualizarRol("no-existe", "gestor"));
});

test("actualizarAccesoCategorias configura 'Todas las categorías' con su nivel general", async () => {
  const actualizado = await actualizarAccesoCategorias("u-2", true, "ver");
  assert.equal(actualizado.accesoTodasCategorias, true);
  assert.equal(actualizado.nivelGeneral, "ver");
  await actualizarAccesoCategorias("u-2", false, "sin-acceso");
  assert.equal((await getUsuario("u-2")).accesoTodasCategorias, false);
});

test("actualizarPermisoCategoria agrega, actualiza sin duplicar y elimina con 'sin-acceso'", async () => {
  await actualizarPermisoCategoria("u-2", "Denuncia", "ver");
  let usuario = await getUsuario("u-2");
  assert.equal(usuario.permisos.filter((p) => p.categoria === "Denuncia").length, 1);

  await actualizarPermisoCategoria("u-2", "Denuncia", "editar");
  usuario = await getUsuario("u-2");
  const denuncia = usuario.permisos.filter((p) => p.categoria === "Denuncia");
  assert.equal(denuncia.length, 1);
  assert.equal(denuncia[0].nivel, "editar");

  await actualizarPermisoCategoria("u-2", "Denuncia", "sin-acceso");
  usuario = await getUsuario("u-2");
  assert.equal(usuario.permisos.filter((p) => p.categoria === "Denuncia").length, 0);
});

test("actualizarPermisoCategoria rechaza categoría vacía o id inexistente", async () => {
  await assert.rejects(() => actualizarPermisoCategoria("u-2", "   ", "ver"));
  await assert.rejects(() => actualizarPermisoCategoria("no-existe", "Subsidio", "ver"));
});
