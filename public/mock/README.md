# Mock del backend (carpeta de pruebas)

Archivos de prueba para desarrollar el frontend **sin esperar al backend**. Cuando el
backend exista, esta carpeta se puede borrar.

## Archivos

| Archivo | Para qué sirve |
| --- | --- |
| `solicitudes-ejemplo.csv` | Archivo de prueba válido: pulsa "Cargar archivo" en el banner del dashboard y elígelo para probar el flujo completo. |
| `dashboard.json` | Respuesta simulada del backend tras procesar el archivo. Es el **contrato** que el backend real debe devolver. |

## Flujo actual (sin backend)

1. El usuario pulsa "Cargar archivo" en el banner (`DashboardBanner.astro`) y
   elige un archivo (validación de tipo y tamaño).
2. Al quedar "Listo", el front hace `fetch("/mock/dashboard.json")`.
3. El dashboard escucha el evento `sira:dashboard-data` y genera solos los
   indicadores (`DashboardModules`), la gráfica por categoría
   (`DashboardChart`) y la tabla (`DashboardTable`).

## Cómo conectar el backend real

En `src/scripts/dashboard-data.ts`:

1. Cambiar `DASHBOARD_DATA_URL` por el endpoint real (ej. `/api/carga`).
2. En `loadDashboardData`, hacer `POST` con el archivo (`FormData`) en lugar de
   `GET` del mock, y devolver la respuesta con el mismo shape.
3. Borrar esta carpeta.

## Contrato del JSON

```jsonc
{
  "fuente": {
    "archivo": "nombre-del-archivo-procesado.csv",
    "registros": 8,
    "procesadoEn": "2026-12-12T10:30:00.000Z" // ISO 8601
  },
  "categorias": [
    // Opcional: alimenta la gráfica "Casos por categoría".
    // Si no viene, el front la deriva agrupando la columna "categoria" de la tabla.
    { "etiqueta": "Subsidio", "valor": 3 }
  ],
  "resumen": [
    {
      "id": "pendientes",
      "etiqueta": "Pendientes",
      "valor": 3, // number o string
      "detalle": "Esperando revisión" // opcional
    }
  ],
  "tablas": [
    {
      "id": "solicitudes",
      "titulo": "Solicitudes importadas",
      "columnas": [
        // Las columnas usan los nombres reales del Excel/backend
        // (ID, CODIGO CASO, CEDULA, TELEFONO, DIRECCION, DENUNCIANTE,
        // TELEFONO ALT., FECHA, ESTATUS, Asunto, DESCRIP) más CATEGORIA,
        // la columna de agrupación que usa la vista de Categorías.
        { "id": "CODIGO CASO", "etiqueta": "N° de caso" },
        // tipo opcional: "texto" (default) | "numero" | "estado"
        // "estado" renderiza un chip con color (Aprobado/Pendiente/Rechazado)
        { "id": "ESTATUS", "etiqueta": "Estatus", "tipo": "estado" }
      ],
      "filas": [
        // cada fila es un objeto cuyas claves matchean columnas[].id;
        // claves faltantes o vacías se muestran como "—".
        // FECHA admite serial de Excel (número, ej. 46023) o ISO 8601:
        // el front la formatea siempre a dd/mm/aaaa.
        { "CODIGO CASO": "SIRA-2026-0001", "ESTATUS": "Pendiente", "CATEGORIA": "Subsidio", "FECHA": 46023 }
      ]
    }
  ]
}
```

- El backend **define las columnas**: el front las renderiza tal cual vienen,
  sin conocer la estructura de antemano. Si mañana agregan una columna, aparece sola.
- Hoy el dashboard muestra la primera tabla del array (`tablas[0]`).
- `categorias` alimenta la gráfica de barras: la categoría con más casos se
  destaca en el acento cálido. Es opcional (ver fallback arriba).
- Valores de estado con chip de color: `Aprobado`, `Pendiente`, `Rechazado`
  (insensible a mayúsculas/acentos; cualquier otro valor sale con chip neutro).
