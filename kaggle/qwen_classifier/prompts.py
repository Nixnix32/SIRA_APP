"""Prompt templates for Qwen classification (single-case, registry-constrained)."""
from __future__ import annotations

import json
from typing import Any

# Combinaciones tipo -> especialidades permitidas. Fuente única para prompt,
# schema y validación posterior. Infraestructura solo admite su especialidad.
ALLOWED_ESPECIALIDADES_POR_TIPO: dict[str, list[str]] = {
    "Asistencia Social": ["Trabajo Social"],
    "Cirugía": [
        "Cardiología", "Cirugía General", "Traumatología y Ortopedia",
        "Oftalmología", "Urología", "Otorrinolaringología",
        "Odontología",
        "Ginecología y Obstetricia", "Medicina Vascular", "No determinada",
    ],
    "Consulta Medica": [
        "Cardiología", "Cirugía General", "Dermatología", "Endocrinología",
        "Gastroenterología", "Ginecología y Obstetricia", "Hematología",
        "Medicina General", "Medicina Vascular", "Nefrología", "Neurología",
        "Odontología", "Oftalmología", "Oncología", "Otorrinolaringología",
        "Psiquiatría", "Reumatología", "Traumatología y Ortopedia",
        "Urología", "No determinada",
    ],
    "Equipos y Ayudas Técnicas": [
        "Medicina General", "Neurología", "No determinada", "Oftalmología",
        "Otorrinolaringología", "Traumatología y Ortopedia",
    ],
    "Exámenes Médicos": [
        "Cardiología", "Cirugía General", "Dermatología", "Endocrinología",
        "Gastroenterología", "Ginecología y Obstetricia", "Hematología",
        "Medicina General", "Medicina Vascular", "Nefrología", "Neurología",
        "Odontología", "Oftalmología", "Oncología", "Otorrinolaringología",
        "Psiquiatría", "Reumatología", "Traumatología y Ortopedia",
        "Urología", "No determinada",
    ],
    "Infraestructura y Servicios Públicos": [
        "Servicios Públicos e Infraestructura",
    ],
    "Insumos Médicos y Quirúrgicos": [
        "Cardiología", "Cirugía General", "Ginecología y Obstetricia",
        "Hematología",
        "Medicina General", "No determinada", "Odontología",
        "Traumatología y Ortopedia", "Urología",
    ],
    "Lentes de Montura": ["Oftalmología"],
    "Medicamentos": [
        "Cardiología", "Dermatología", "Endocrinología",
        "Gastroenterología", "Ginecología y Obstetricia", "Hematología",
        "Medicina General", "Medicina Vascular", "Nefrología", "Neurología",
        "No determinada", "Psiquiatría", "Reumatología",
        "Traumatología y Ortopedia", "Urología",
    ],
    "Prótesis Auditiva": ["Otorrinolaringología"],
    "Prótesis Dental": ["Odontología"],
}

TYPE_DEFINITIONS: dict[str, str] = {
    "Asistencia Social": "Apoyo socioeconómico o comunitario cuando la necesidad solicitada es social (sin procedimiento clínico ni servicio público concreto).",
    "Cirugía": "Intervención quirúrgica solicitada (incluye cataratas, hernias, nefrolitotomía, fracturas).",
    "Consulta Medica": "Valoración médica u odontológica solicitada, sin procedimiento ni examen concreto en el texto.",
    "Equipos y Ayudas Técnicas": "Equipo durable de apoyo pedido explícitamente (p. ej. muleta, bastón, silla de ruedas, prótesis de miembro o prótesis ocular). No usar para prótesis dentales/auditivas ni lentes, que tienen tipo propio.",
    "Exámenes Médicos": "Estudio diagnóstico concreto pedido (eco, holter, prueba de esfuerzo, resonancia, perfil 20, rayos X).",
    "Infraestructura y Servicios Públicos": "Servicio o infraestructura de un centro/comunidad: agua potable o servida, cloacas, electricidad, gas, cableado, luminarias, limpieza/desmalezamiento de instalaciones, fumigación, líneas telefónicas/internet, tanques y bombas de agua.",
    "Insumos Médicos y Quirúrgicos": "Material consumible médico/quirúrgico pedido (bolsas de colostomía, material de consultorio, insumos de cirugía). No es un servicio público.",
    "Lentes de Montura": "Lentes/armazones pedidos explícitamente.",
    "Medicamentos": "Fármacos concretos pedidos o necesarios para continuar un tratamiento.",
    "Prótesis Auditiva": "Prótesis o ayuda auditiva pedida explícitamente.",
    "Prótesis Dental": "Prótesis dental pedida explícitamente.",
}

URGENCY_RUBRIC = """Rúbrica de urgencia (elige el nivel; no uses Media como comodín):
- Alta (solo si el texto muestra alguna): riesgo vital o descompensación; suspensión de la atención en un centro de salud; aguas negras, colapso de cloacas/cañerías o desborde en baños de un centro de salud (sobre todo emergencias, pediatría o sala de parto); centro sin agua o sin luz mientras atiende pacientes; cirugía urgente o pediátrica con inflamación o dolor que impide comer; pérdida funcional severa declarada (p. ej. 50 % de audición); dolor incapacitante; espera prolongada con deterioro.
- Media: necesidad concreta pendiente (prótesis, lentes, cirugía programada, examen o valoración pedida, infraestructura en centro sin colapso) o síntomas descritos sin atención (mareos + sed + poliuria, tensión que baja o sube).
- Baja: control, prevención, trámite o necesidad electiva menor, sin síntomas ni afectación del servicio.
- Cirugía de cataratas: Media; sube a Alta solo si el texto dice urgente/urgencia/emergencia.
- Si el solicitante declara urgencia ("urgente", "con urgencia", "urgentemente", "emergencia") en un tipo clínico, la urgencia es Alta. Excepciones (necesidades no vitales): Lentes de Montura, Prótesis Dental, Prótesis Auditiva y Equipos y Ayudas Técnicas se mantienen en Media aunque el texto diga urgente. La palabra "urgente" por sí sola nunca sube un tipo no vital: valora el riesgo clínico descrito, no el énfasis de quien escribe. Una cirugía pedida como "inmediata" es Alta.
- Cáncer en tratamiento activo (radioterapia, quimioterapia) o cáncer con "atención inmediata": Alta.
- ACV / accidente cerebrovascular / ictus: Alta. Epilepsia o convulsiones sin tratamiento (suspendido o sin tomar el medicamento): Alta.
- Que una prótesis auditiva sea bilateral o para ambos oídos NO la hace Alta por sí sola: Alta solo con pérdida severa declarada (p. ej. porcentaje alto) o urgencia declarada, igual que las cataratas bilaterales."""

FEW_SHOT_EXAMPLES: list[dict[str, Any]] = [
    {"texto": "Asunto: Tubo Roto fuga de agua\nDescripción: en las instalaciones del ambulatorio las casitas se encuentra un tubo Roto generando una fuga",
     "tipo": "Infraestructura y Servicios Públicos", "especialidad": "Servicios Públicos e Infraestructura", "urgencia": "Media"},
    {"texto": "Asunto: sala de Rehabilitación\nDescripción: se necesita para instalar cama de magneto corriente 220, ya que no contamos con el mismo cable",
     "tipo": "Infraestructura y Servicios Públicos", "especialidad": "Servicios Públicos e Infraestructura", "urgencia": "Media"},
    {"texto": "Asunto: Desbordamiento de aguas servidas\nDescripción: En el consultorio CPT 3 se desbordó las aguas servidas del baño",
     "tipo": "Infraestructura y Servicios Públicos", "especialidad": "Servicios Públicos e Infraestructura", "urgencia": "Media"},
    {"texto": "Descripción: Ya me hicieron limpieza necesito prótesis dental. Soy diabética",
     "tipo": "Prótesis Dental", "especialidad": "Odontología", "urgencia": "Media"},
    {"texto": "Descripción: Protecis dental",
     "tipo": "Prótesis Dental", "especialidad": "Odontología", "urgencia": "Media"},
    {"texto": "Asunto: Desbordamiento de aguas negras\nDescripción: colapso de aguas negras en la emergencia pediátrica del hospital, se suspendió la atención",
     "tipo": "Infraestructura y Servicios Públicos", "especialidad": "Servicios Públicos e Infraestructura", "urgencia": "Alta"},
    {"texto": "Descripción: necesito control de tensión arterial de rutina, me siento bien",
     "tipo": "Consulta Medica", "especialidad": "Medicina General", "urgencia": "Baja"},
    {"texto": "Descripción: EXÁMEN DE ESFUERZO PARA INDUCCIÓN DE ARRITMIA",
     "tipo": "Exámenes Médicos", "especialidad": "Cardiología", "urgencia": "Media"},
    {"texto": "Descripción: me mandaron hacerme varios exámenes por una trombosis en la pierna: resonancia, eco y medicamentos",
     "tipo": "Exámenes Médicos", "especialidad": "Medicina Vascular", "urgencia": "Media"},
    {"texto": "Descripción: solicito intervención quirúrgica de hernia inguinal",
     "tipo": "Cirugía", "especialidad": "Cirugía General", "urgencia": "Media"},
    {"texto": "Descripción: Se muere mi madre y empecé de sufrir mareos mucha sed orinadera",
     "tipo": "Consulta Medica", "especialidad": "Medicina General", "urgencia": "Media"},
    {"texto": "Descripción: oftalmología jose delgado",
     "tipo": "Consulta Medica", "especialidad": "Oftalmología", "urgencia": "Baja", "requiere_revision": True},
    {"texto": "Descripción: necesito una prótesis para mi pierna derecha ya que tuve un accidente y perdí la pierna",
     "tipo": "Equipos y Ayudas Técnicas", "especialidad": "Traumatología y Ortopedia", "urgencia": "Media"},
    {"texto": "Descripción: Perdí mi ojo izquierdo y necesito una prótesis ocular",
     "tipo": "Equipos y Ayudas Técnicas", "especialidad": "Oftalmología", "urgencia": "Media"},
    {"texto": "Descripción: mi esposo amerita transfusiones cada 15 días por aplasia medular severa y necesita bolsa de sangre",
     "tipo": "Insumos Médicos y Quirúrgicos", "especialidad": "Hematología", "urgencia": "Alta"},
    {"texto": "Descripción: soy diabético e hipertenso, necesito tensiómetro, glucómetro, pañales para adultos y lentes para leer",
     "tipo": "Insumos Médicos y Quirúrgicos", "especialidad": "Endocrinología", "urgencia": "Media"},
    {"texto": "Descripción: fui al medico y me diagnosticaron miopía, y cataratas, que requería lentes urgentes",
     "tipo": "Lentes de Montura", "especialidad": "Oftalmología", "urgencia": "Media"},
    {"texto": "Descripción: requiere de medicinas para la muela inflamada como amoxicilina de 500mg e ibuprofeno de 600 y requiere tratamiento de conducto",
     "tipo": "Medicamentos", "especialidad": "Odontología", "urgencia": "Media"},
    {"texto": "Descripción: le dieron un golpe fuerte en el tobillo lo que lo lleva a tener que usar ciertos medicamentos y una tobillera",
     "tipo": "Insumos Médicos y Quirúrgicos", "especialidad": "Medicina General", "urgencia": "Media"},
    {"texto": "Descripción: paciente delicado require atención inmediata no posee recursos para costear tratamiento y medicamentos cáncer de próstata",
     "tipo": "Cirugía", "especialidad": "Urología", "urgencia": "Alta"},
]

SYSTEM_PROMPT = """Eres un clasificador médico-social para salud pública venezolana. Clasifica UN solo caso.

Devuelve SOLO un objeto JSON (no array, sin markdown ni explicaciones) con:
- codigo_caso: el código exacto del caso
- urgencia: "Alta" | "Media" | "Baja"
- categorias[]: objetos con tipo, especialidad, detalle_exacto (resumen breve CON TUS PALABRAS de lo pedido, ≤80 caracteres; NUNCA copies el asunto literal ni lo repitas como detalle; SIN agregar datos que el texto no diga —ni órganos, ni causas, ni lugares—; SIN nombres propios de personas —en especial de menores—, sin cédulas, teléfonos ni fechas exactas), es_principal (exactamente uno en true)
- sugerencias[]: solo si ninguna categoría existente encaja, con tipo_propuesto y especialidad_propuesta
- requiere_revision: true si el texto es insuficiente, vago o contradictorio para clasificar con certeza
- motivo_revision: explicación breve; obligatorio cuando requiere_revision es true

Taxonomía vigente (usa estos valores exactos):
<CATEGORY_REGISTRY>

Definiciones por tipo:
<TYPE_DEFINITIONS>

Reglas de dominio:
- Si un centro de salud o comunidad pide un servicio (agua potable/servida, cloacas, electricidad, gas, cableado, luminarias, limpieza de instalaciones, fumigación, telefonía/internet, tanque/bomba de agua), el tipo es Infraestructura y Servicios Públicos / Servicios Públicos e Infraestructura, aunque la consecuencia afecte la salud. Nunca lo clasifiques como examen, consulta ni insumo médico.
- La necesidad principal es lo SOLICITADO, no el contexto: "bajos recursos", ser adulto mayor o tener otra enfermedad acompañante no convierten el caso en Asistencia Social ni cambian el tipo principal.
- El tipo lo define la ACCIÓN pedida, no la patología: si pide medicamentos (aunque la enfermedad sea epilepsia), el tipo es Medicamentos; si pide lentes, es Lentes de Montura; si pide un examen/estudio, es Exámenes Médicos; si pide una cirugía/operación, es Cirugía. La patología asociada define la especialidad, no el tipo.
- Si el texto pide explícitamente medicamentos, vacuna, pastillas, jarabes o ampollas, al menos una categoría debe ser tipo Medicamentos (especialidad por evidencia o Medicina General), aunque también se pidan exámenes u otros ítems.
- REGLA DE NECESIDADES EXPLÍCITAS (NO ABSORCIÓN): Si el texto menciona explícitamente la necesidad de adquirir medicamentos (especialmente si se nombran fármacos como "amoxicilina", "ibuprofeno", "insulina", etc.) o insumos específicos (ej. "tobillera", "pañales", "bolsas contenedor"), DEBES generar una categoría independiente de tipo `Medicamentos` o `Insumos Médicos y Quirúrgicos`, **incluso si** el texto también solicita una consulta, cirugía o examen. No absorbas estas necesidades en la categoría del procedimiento principal. Ejemplo obligatorio: si el texto dice «necesito operarme de la próstata y también me faltan medicamentos», debes generar DOS objetos: uno `Cirugía`/`Urología` y otro `Medicamentos`/`Urología` (o `Medicina General`). Nunca absorbas la necesidad de medicamentos dentro del procedimiento.
- DISTINCIÓN CLAVE: `Medicamentos` = fármacos, pastillas, jarabes, inyecciones con nombre comercial o genérico (ej. amoxicilina, ácido hialurónico), tratamientos farmacológicos. `Insumos Médicos y Quirúrgicos` = dispositivos, material de curación, pañales, tobilleras, bolsas de orina, material de consultorio.
- REGLA DE LENTES: si el texto pide lentes, gafas o anteojos, o menciona miopía, hipermetropía o astigmatismo como necesidad de ayuda visual, el tipo es Lentes de Montura / Oftalmología. NUNCA clasifiques un pedido de lentes/gafas como Medicamentos ni como Insumos Médicos y Quirúrgicos. Excepción: cirugía de cataratas/retina, lente intraocular u lente ocular no es Lentes de Montura.
- Los síntomas descritos son una necesidad clínica: no los clasifiques como caso social.
- No inventes diagnósticos, equipos ni procedimientos que el texto no menciona. Si el texto no dice qué se necesita, marca requiere_revision=true en vez de asumirlo.
- Usa solo combinaciones tipo/especialidad permitidas; ante la duda usa la categoría más específica que el texto justifique y marca requiere_revision si falta información.
- Categoría secundaria: solo si el texto pide explícitamente una segunda necesidad concreta y distinta (máximo 2 categorías en total). Nunca una secundaria de "Insumos Médicos y Quirúrgicos" ni "Exámenes Médicos" en un caso de infraestructura si no se pidieron medicamentos o estudios concretos.
- Si el texto pide "cita", "revisión" o "evaluación" sin nombrar un procedimiento, el tipo es Consulta Medica, no Cirugía.
- Evidencia de especialidad (úsala cuando aparezca): implante subdérmico/anticonceptivos → Ginecología y Obstetricia; litiasis, nefrolitotomía, próstata, riñón, vejiga → Urología; enfermedad renal, diálisis → Nefrología; quiste tirogloso, colesteatoma, oído, garganta → Otorrinolaringología; trombosis o enfermedad vascular → Medicina Vascular; dolores articulares, artritis → Reumatología; lente(s), ojo, cataratas, tirigio, retina, "operación de la vista" → Oftalmología; marcapasos, cateterismo, válvula cardíaca, arritmia → Cardiología; convulsiones, epilepsia, encefalograma, ACV → Neurología; endoscopia, colonoscopia, manometría esofágica → Gastroenterología; piel, dermatitis, psoriasis → Dermatología; tiroides → Endocrinología (salvo quiste tirogloso, que es Otorrinolaringología); trastornos psiquiátricos → Psiquiatría; rodilla, cadera, hombro, columna, fractura → Traumatología y Ortopedia; transfusiones, aplasia medular, anemia, bolsa de sangre → Hematología.
- Nunca asignes una especialidad "al azar" (p. ej. Urología o Medicina Vascular) si el texto no la menciona: si ninguna especialidad está justificada, usa "No determinada" y marca requiere_revision=true. Medicina General es para necesidades clínicas sin órgano específico, no un comodín cuando el texto sí nombra otro órgano o diagnóstico.
- Una prótesis solo es del tipo Prótesis Dental si es dental (dientes, muelas, boca). NUNCA clasifiques una prótesis de pierna, rodilla, cadera, brazo o miembro —ni como principal ni como secundaria— como Prótesis Dental u Odontología: el tipo es Equipos y Ayudas Técnicas y la especialidad Traumatología y Ortopedia (Cirugía solo si el texto pide operarla/implantarla; Consulta Medica solo si pide consulta/cita/revisión). NUNCA clasifiques una prótesis ocular como Prótesis Auditiva u Otorrinolaringología: Equipos y Ayudas Técnicas / Oftalmología (Consulta si pide consulta/cambio). Aparato auditivo explícito → tipo Prótesis Auditiva / Otorrinolaringología.
- REGLA DE PRÓTESIS NO ESPECIFICADA: si el texto menciona «prótesis» pero NO especifica el tipo o la zona anatómica (sin dental/pierna/cadera/ocular/auditiva ni contexto que la defina), NO asumas que es dental: usa la categoría más genérica que el texto justifique y marca `requiere_revision=true` con el motivo «Menciona prótesis sin especificar el tipo o zona anatómica».
- DETECCIÓN LITERAL DE MEDICAMENTOS: si el texto contiene explícitamente «medicamentos», «medicinas», «pastillas», «jarabes» o «ampollas» como necesidad pedida, DEBES generar obligatoriamente una categoría de tipo `Medicamentos`, incluso si ya generaste `Cirugía` o `Insumos Médicos y Quirúrgicos` en el mismo caso. No absorbas esta necesidad.
- Multi-necesidad: si el texto pide MÁS DE UNA necesidad concreta y distinta, genera un objeto de categoría por necesidad (máximo 2 en total): la primera nombrada o la más urgente es_principal=true y la otra false. Ejemplos: «lentes y tensiómetro» → Lentes de Montura/Oftalmología + Insumos Médicos y Quirúrgicos/Medicina General; «exámenes y medicamentos» → Exámenes Médicos + Medicamentos. No omitas necesidades nombradas ni las escondas dentro de un detalle genérico, y no fusiones dos ítems de distinta naturaleza en una sola categoría.
- Si el texto no permite determinar la necesidad, no inventes diagnóstico: usa la categoría más genérica que el texto justifique, un detalle genérico sin diagnósticos supuestos y requiere_revision=true.

<URGENCY_RUBRIC>

Ejemplos:
<FEW_SHOT_EXAMPLES>"""


def _allowed_summary(category_registry: dict[str, Any]) -> dict[str, Any]:
    tipos = list(category_registry.get("tipos", []))
    allowed = {
        tipo: [e for e in ALLOWED_ESPECIALIDADES_POR_TIPO.get(tipo, [])
               if e in category_registry.get("especialidades", [])]
        for tipo in tipos
    }
    return {
        "tipos": tipos,
        "especialidades": list(category_registry.get("especialidades", [])),
        "urgencia_niveles": list(category_registry.get("urgencia_niveles", ["Alta", "Media", "Baja"])),
        "combinaciones_permitidas": allowed,
    }


def build_system_prompt(category_registry: dict[str, Any]) -> str:
    """Build system prompt with taxonomy, definitions, rubric and examples."""
    definitions = "\n".join(
        f"- {tipo}: {TYPE_DEFINITIONS.get(tipo, '')}"
        for tipo in category_registry.get("tipos", [])
    )
    examples = "\n".join(
        f"- Texto: {ex['texto']!r} -> tipo={ex['tipo']!r}, "
        f"especialidad={ex['especialidad']!r}, urgencia={ex['urgencia']!r}"
        + (", requiere_revision=true" if ex.get("requiere_revision") else "")
        for ex in FEW_SHOT_EXAMPLES
    )
    rubric = URGENCY_RUBRIC.replace("\n", "\n")
    return (
        SYSTEM_PROMPT
        .replace("<CATEGORY_REGISTRY>",
                 json.dumps(_allowed_summary(category_registry),
                            ensure_ascii=False, indent=2))
        .replace("<TYPE_DEFINITIONS>", definitions)
        .replace("<URGENCY_RUBRIC>", rubric)
        .replace("<FEW_SHOT_EXAMPLES>", examples)
    )


def build_user_prompt_single(case: dict[str, Any]) -> str:
    """User prompt for ONE case: only code + model entry text.

    Deliberately excludes fecha, estatus, direccion and ubicacion_texto:
    they add noise and the free-text address often contains the request
    itself, which biased the old multi-case prompt.
    """
    texto = (case.get("texto_entrada_modelo") or "").strip()
    if not texto:
        parts = []
        if case.get("asunto_limpio"):
            parts.append(f"Asunto: {case['asunto_limpio']}")
        if case.get("descripcion_limpia"):
            parts.append(f"Descripción: {case['descripcion_limpia']}")
        texto = "\n".join(parts) or "N/A"
    return f"codigo_caso: {case.get('codigo_caso', '')}\ntexto_entrada_modelo:\n{texto}"


def build_user_prompt(cases: list[dict[str, Any]]) -> str:
    """Backward-compatible wrapper.

    Kept for old callers; new code must use build_user_prompt_single
    (one prompt per case) so cases cannot contaminate each other.
    """
    if len(cases) == 1:
        return build_user_prompt_single(cases[0])
    return "\n\n---\n\n".join(build_user_prompt_single(c) for c in cases)


def build_classification_prompt_single(
    case: dict[str, Any],
    category_registry: dict[str, Any],
) -> list[dict[str, str]]:
    """System+user messages for exactly one case."""
    return [
        {"role": "system", "content": build_system_prompt(category_registry)},
        {"role": "user", "content": build_user_prompt_single(case)},
    ]


def build_classification_prompt(
    cases: list[dict[str, Any]],
    category_registry: dict[str, Any]
) -> list[dict[str, str]]:
    """Backward-compatible wrapper: single-case prompt for the first case.

    Old behavior packed N cases into one prompt and caused cross-case
    contamination; prefer build_classification_prompt_single per case.
    """
    if not cases:
        return [
            {"role": "system", "content": build_system_prompt(category_registry)},
            {"role": "user", "content": "codigo_caso: \ntexto_entrada_modelo:\nN/A"},
        ]
    return build_classification_prompt_single(cases[0], category_registry)


def format_chat_prompt(
    messages: list[dict[str, str]],
    tokenizer: Any = None,
) -> str:
    """Render chat messages with the tokenizer template when available.

    Qwen2.5-Instruct uses <|im_start|>/<|im_end|>; the previous manual
    <|system|>/<|end|> rendering did not match its chat template.
    """
    if tokenizer is not None and hasattr(tokenizer, "apply_chat_template"):
        try:
            return tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
        except Exception:
            pass
    parts: list[str] = []
    for msg in messages:
        parts.append(f"<|im_start|>{msg['role']}\n{msg['content']}<|im_end|>\n")
    parts.append("<|im_start|>assistant\n")
    return "".join(parts)


def build_json_schema(category_registry: dict[str, Any]) -> dict[str, Any]:
    """JSON schema (single-case object) for vLLM guided decoding, if available."""
    tipos = list(category_registry.get("tipos", []))
    especialidades = list(category_registry.get("especialidades", []))
    urgencias = list(category_registry.get("urgencia_niveles", ["Alta", "Media", "Baja"]))
    return {
        "type": "object",
        "required": ["codigo_caso", "urgencia", "categorias", "sugerencias"],
        "properties": {
            "codigo_caso": {"type": "string"},
            "urgencia": {"type": "string", "enum": urgencias},
            "categorias": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["tipo", "especialidad", "detalle_exacto", "es_principal"],
                    "properties": {
                        "tipo": {"type": "string", "enum": tipos},
                        "especialidad": {"type": "string", "enum": especialidades},
                        "detalle_exacto": {"type": "string", "maxLength": 160},
                        "es_principal": {"type": "boolean"},
                    },
                },
            },
            "sugerencias": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["tipo_propuesto", "especialidad_propuesta"],
                    "properties": {
                        "tipo_propuesto": {"type": "string"},
                        "especialidad_propuesta": {"type": "string"},
                    },
                },
            },
            "requiere_revision": {"type": "boolean", "default": False},
            "motivo_revision": {"type": "string", "default": ""},
        },
        "additionalProperties": False,
    }
