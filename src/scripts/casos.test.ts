import { test } from "node:test";
import assert from "node:assert/strict";
import {
  obtenerCategorias,
  obtenerCasosPorCategoria,
  leerCampo,
  textoGuion,
  formatearFecha,
  CAMPO_CATEGORIA,
} from "./casos.ts";
import type { DashboardData, DashboardFila } from "./dashboard-data.ts";

const dataBase: DashboardData = {
  fuente: { archivo: "prueba.xlsx", registros: 3, procesadoEn: "2026-12-12T10:30:00.000Z" },
  resumen: [],
  tablas: [
    {
      id: "solicitudes",
      titulo: "Solicitudes importadas",
      columnas: [
        { id: "ID", etiqueta: "ID" },
        { id: "CATEGORIA", etiqueta: "Categoría" },
      ],
      filas: [
        { ID: 1, CATEGORIA: "Salud", ESTATUS: "Pendiente" },
        { ID: 2, CATEGORIA: " Salud ", ESTATUS: "Aprobado" },
        { ID: 3, CATEGORIA: "Infraestructura", ESTATUS: "Pendiente" },
      ],
    },
  ],
};

test("obtenerCategorias limpia espacios con trim y fusiona duplicados", () => {
  const data: DashboardData = {
    ...dataBase,
    categorias: [
      { etiqueta: " Salud ", valor: 2 },
      { etiqueta: "Salud", valor: 1 },
      { etiqueta: "Infraestructura", valor: 2 },
    ],
  };
  const categorias = obtenerCategorias(data);
  assert.deepEqual(categorias, [
    { etiqueta: "Salud", valor: 3 },
    { etiqueta: "Infraestructura", valor: 2 },
  ]);
});

test("obtenerCategorias ordena de mayor a menor y descarta valores sin casos", () => {
  const data: DashboardData = {
    ...dataBase,
    categorias: [
      { etiqueta: "B", valor: 1 },
      { etiqueta: "A", valor: 5 },
      { etiqueta: "Cero", valor: 0 },
      { etiqueta: "   ", valor: 4 },
    ],
  };
  assert.deepEqual(obtenerCategorias(data), [
    { etiqueta: "A", valor: 5 },
    { etiqueta: "B", valor: 1 },
  ]);
});

test("obtenerCategorias devuelve lista vacía cuando el backend manda un array vacío y no hay tabla usable", () => {
  const data: DashboardData = { ...dataBase, categorias: [], tablas: [] };
  assert.deepEqual(obtenerCategorias(data), []);
});

test("obtenerCategorias con una sola categoría la devuelve tal cual", () => {
  const data: DashboardData = { ...dataBase, categorias: [{ etiqueta: "Única", valor: 7 }] };
  assert.deepEqual(obtenerCategorias(data), [{ etiqueta: "Única", valor: 7 }]);
});

test("obtenerCategorias deriva de la tabla cuando el backend no manda 'categorias' (comportamiento previo de la gráfica)", () => {
  const categorias = obtenerCategorias(dataBase);
  assert.deepEqual(categorias, [
    { etiqueta: "Salud", valor: 2 },
    { etiqueta: "Infraestructura", valor: 1 },
  ]);
});

test("obtenerCasosPorCategoria filtra por CATEGORIA con trim e ignorando mayúsculas", () => {
  const casos = obtenerCasosPorCategoria(dataBase, " salud ");
  assert.equal(casos.length, 2);
  assert.deepEqual(casos.map((caso) => caso.ID), [1, 2]);
});

test("obtenerCasosPorCategoria devuelve vacío si la categoría no existe o el nombre viene vacío", () => {
  assert.deepEqual(obtenerCasosPorCategoria(dataBase, "NoExiste"), []);
  assert.deepEqual(obtenerCasosPorCategoria(dataBase, "   "), []);
});

test("leerCampo lee por nombre exacto, tolera claves con espacios y devuelve '' si falta", () => {
  const fila: DashboardFila = { "CEDULA ": " V-123 ", "CODIGO CASO": "SIRA-1" };
  assert.equal(leerCampo(fila, "CEDULA"), "V-123");
  assert.equal(leerCampo(fila, "CODIGO CASO"), "SIRA-1");
  assert.equal(leerCampo(fila, "DESCRIP"), "");
});

test("textoGuion muestra un guion en campos vacíos y recorta espacios", () => {
  assert.equal(textoGuion(""), "—");
  assert.equal(textoGuion("   "), "—");
  assert.equal(textoGuion("  algo "), "algo");
});

test("formatearFecha convierte serial de Excel a fecha legible", () => {
  assert.equal(formatearFecha("44927"), "01/01/2023");
  assert.equal(formatearFecha(44927 as unknown as string), "01/01/2023");
});

test("formatearFecha convierte ISO a fecha legible y deja intactos otros textos", () => {
  assert.equal(formatearFecha("2026-03-05T10:30:00.000Z"), "05/03/2026");
  assert.equal(formatearFecha("2026-12-25"), "25/12/2026");
  assert.equal(formatearFecha("no es fecha"), "no es fecha");
  assert.equal(formatearFecha(""), "—");
});

test("CAMPO_CATEGORIA es la columna de agrupación del contrato", () => {
  assert.equal(CAMPO_CATEGORIA, "CATEGORIA");
});
