/* ---------------------------------------------------------------------------
   Servicio de peticiones (mock tipado, listo para enchufar al backend).
   Bandeja del administrador: peticiones de acceso/registro de usuarios
   (rol + permisos por categoría) y peticiones de casos/solicitudes, con la
   misma máquina de estados. Cada función async marca con "TODO backend" el
   punto exacto donde va el fetch real.
   --------------------------------------------------------------------------- */

import type { RolUsuario } from "./permisos";

export type EstadoPeticion = "pendiente" | "aprobada" | "declinada";

export const ESTADO_PETICION_ETIQUETA: Record<EstadoPeticion, string> = {
  pendiente: "Pendiente",
  aprobada: "Aprobada",
  declinada: "Declinada",
};

export interface ResolucionPeticion {
  /** Nombre visible de quien aprobó o declinó. */
  por: string;
  /** ISO 8601. */
  fecha: string;
  /** Obligatorio cuando se declina. */
  motivo?: string;
}

interface PeticionBase {
  id: string;
  titulo: string;
  detalle: string;
  solicitante: string;
  /** ISO 8601. */
  fechaSolicitud: string;
  estado: EstadoPeticion;
  resolucion?: ResolucionPeticion;
}

/* Petición de acceso/registro: nuevo usuario con rol y categorías pedidas. */
export interface PeticionAcceso extends PeticionBase {
  tipo: "acceso";
  usuarioSolicitado: string;
  rolSolicitado: RolUsuario;
  categoriasSolicitadas: string[];
}

/* Petición de caso/solicitud: alta o revisión de un caso concreto. */
export interface PeticionCaso extends PeticionBase {
  tipo: "caso";
  codigoCaso: string;
  categoria: string;
  asunto: string;
}

export type Peticion = PeticionAcceso | PeticionCaso;

export type ConteoPeticiones = Record<EstadoPeticion, number>;

/* Datos iniciales de ejemplo, coherentes con las categorías del sistema. */
let peticiones: Peticion[] = [
  {
    id: "p-1",
    tipo: "acceso",
    titulo: "Solicitud de acceso — mlopez",
    detalle: "Registro de nueva operadora para la mesa de entradas.",
    solicitante: "Marina López",
    fechaSolicitud: "2026-12-10T09:20:00.000Z",
    estado: "pendiente",
    usuarioSolicitado: "mlopez",
    rolSolicitado: "gestor",
    categoriasSolicitadas: ["Subsidio", "Reclamo"],
  },
  {
    id: "p-2",
    tipo: "acceso",
    titulo: "Solicitud de acceso — jferreira",
    detalle: "Consultor externo con perfil de solo lectura.",
    solicitante: "Juan Ferreira",
    fechaSolicitud: "2026-12-11T14:05:00.000Z",
    estado: "pendiente",
    usuarioSolicitado: "jferreira",
    rolSolicitado: "lectura",
    categoriasSolicitadas: ["Certificación"],
  },
  {
    id: "p-3",
    tipo: "caso",
    titulo: "Alta de caso SIRA-2026-0009",
    detalle: "Revisión previa al alta de un caso cargado por ventanilla.",
    solicitante: "Mesa de entradas",
    fechaSolicitud: "2026-12-12T08:45:00.000Z",
    estado: "pendiente",
    codigoCaso: "SIRA-2026-0009",
    categoria: "Denuncia",
    asunto: "Denuncia por vertido de residuos",
  },
  {
    id: "p-4",
    tipo: "caso",
    titulo: "Alta de caso SIRA-2026-0002",
    detalle: "Reclamo por facturación duplicada.",
    solicitante: "Mesa de entradas",
    fechaSolicitud: "2026-12-08T11:30:00.000Z",
    estado: "aprobada",
    resolucion: {
      por: "Administradora del Sistema",
      fecha: "2026-12-09T10:00:00.000Z",
    },
    codigoCaso: "SIRA-2026-0002",
    categoria: "Reclamo",
    asunto: "Reclamo por facturación",
  },
  {
    id: "p-5",
    tipo: "acceso",
    titulo: "Solicitud de acceso — rcabral",
    detalle: "Alta de gestor para el área de denuncias.",
    solicitante: "Rodrigo Cabral",
    fechaSolicitud: "2026-12-07T16:10:00.000Z",
    estado: "declinada",
    resolucion: {
      por: "Administradora del Sistema",
      fecha: "2026-12-08T09:15:00.000Z",
      motivo: "Documentación de identidad incompleta.",
    },
    usuarioSolicitado: "rcabral",
    rolSolicitado: "gestor",
    categoriasSolicitadas: ["Denuncia"],
  },
];

const clonar = (peticion: Peticion): Peticion => ({
  ...peticion,
  resolucion: peticion.resolucion ? { ...peticion.resolucion } : undefined,
  ...(peticion.tipo === "acceso" ? { categoriasSolicitadas: [...peticion.categoriasSolicitadas] } : {}),
});

function buscarIndice(id: string): number {
  const indice = peticiones.findIndex((peticion) => peticion.id === id);
  if (indice === -1) throw new Error(`No existe una petición con id "${id}".`);
  return indice;
}

export async function listarPeticiones(): Promise<Peticion[]> {
  // TODO backend: GET /api/peticiones
  return peticiones.map(clonar);
}

export async function getPeticion(id: string): Promise<Peticion> {
  // TODO backend: GET /api/peticiones/<id>
  return clonar(peticiones[buscarIndice(id)]);
}

export async function contarPorEstado(): Promise<ConteoPeticiones> {
  // TODO backend: GET /api/peticiones/conteo (o derivar de la lista).
  const conteo: ConteoPeticiones = { pendiente: 0, aprobada: 0, declinada: 0 };
  for (const peticion of peticiones) conteo[peticion.estado] += 1;
  return conteo;
}

export async function aprobarPeticion(id: string, resueltaPor: string): Promise<Peticion> {
  // TODO backend: POST /api/peticiones/<id>/aprobar { resueltaPor }
  const indice = buscarIndice(id);
  const peticion = peticiones[indice];
  if (peticion.estado !== "pendiente") {
    throw new Error(`La petición "${id}" ya fue resuelta (${peticion.estado}).`);
  }
  peticiones[indice] = {
    ...peticion,
    estado: "aprobada",
    resolucion: { por: resueltaPor, fecha: new Date().toISOString() },
  };
  return clonar(peticiones[indice]);
}

export async function declinarPeticion(id: string, motivo: string, resueltaPor: string): Promise<Peticion> {
  // TODO backend: POST /api/peticiones/<id>/declinar { motivo, resueltaPor }
  const observacion = motivo.trim();
  if (!observacion) throw new Error("Declinar exige un motivo u observación.");
  const indice = buscarIndice(id);
  const peticion = peticiones[indice];
  if (peticion.estado !== "pendiente") {
    throw new Error(`La petición "${id}" ya fue resuelta (${peticion.estado}).`);
  }
  peticiones[indice] = {
    ...peticion,
    estado: "declinada",
    resolucion: { por: resueltaPor, fecha: new Date().toISOString(), motivo: observacion },
  };
  return clonar(peticiones[indice]);
}
