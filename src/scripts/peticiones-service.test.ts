import { test } from "node:test";
import assert from "node:assert/strict";
import {
  listarPeticiones,
  contarPorEstado,
  getPeticion,
  aprobarPeticion,
  declinarPeticion,
} from "./peticiones-service.ts";

test("listarPeticiones incluye peticiones de acceso y de caso", async () => {
  const peticiones = await listarPeticiones();
  assert.ok(peticiones.some((p) => p.tipo === "acceso"));
  assert.ok(peticiones.some((p) => p.tipo === "caso"));
});

test("aprobarPeticion la marca como aprobada con quién y cuándo resolvió", async () => {
  const antes = await contarPorEstado();
  const aprobada = await aprobarPeticion("p-1", "Administradora del Sistema");
  assert.equal(aprobada.estado, "aprobada");
  assert.equal(aprobada.resolucion?.por, "Administradora del Sistema");
  assert.ok(aprobada.resolucion?.fecha);
  const despues = await contarPorEstado();
  assert.equal(despues.pendiente, antes.pendiente - 1);
  assert.equal(despues.aprobada, antes.aprobada + 1);
});

test("declinarPeticion exige un motivo u observación", async () => {
  await assert.rejects(() => declinarPeticion("p-2", "   ", "Administradora del Sistema"));
  await assert.rejects(() => declinarPeticion("p-2", "", "Administradora del Sistema"));
});

test("declinarPeticion la marca como declinada y guarda motivo y resolvedor", async () => {
  const declinada = await declinarPeticion("p-2", "Documentación incompleta.", "Administradora del Sistema");
  assert.equal(declinada.estado, "declinada");
  assert.equal(declinada.resolucion?.motivo, "Documentación incompleta.");
  assert.equal(declinada.resolucion?.por, "Administradora del Sistema");
});

test("no se puede operar una petición ya resuelta", async () => {
  await assert.rejects(() => aprobarPeticion("p-1", "Alguien"));
  await assert.rejects(() => declinarPeticion("p-1", "Motivo", "Alguien"));
});

test("aprobar/declinar rechazan un id inexistente", async () => {
  await assert.rejects(() => aprobarPeticion("no-existe", "Alguien"));
  await assert.rejects(() => declinarPeticion("no-existe", "Motivo", "Alguien"));
});

test("getPeticion devuelve la petición por id", async () => {
  const peticion = await getPeticion("p-3");
  assert.equal(peticion.id, "p-3");
  assert.equal(peticion.estado, "pendiente");
});
