"""Core classification logic: single-case prompts, robust parsing, registry validation."""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from .prompts import (
    ALLOWED_ESPECIALIDADES_POR_TIPO,
    build_classification_prompt_single,
    build_json_schema,
    format_chat_prompt,
)

log = logging.getLogger(__name__)


def batched(items: list[Any], size: int) -> Iterator[list[Any]]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


def fetch_cases_from_db(db_path: str) -> list[dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    query = """
        SELECT
            c.id, c.codigo_caso, c.cedula_raw, c.denunciante,
            c.telefono_raw, c.telefono_alt_raw, c.direccion,
            c.estatus, c.fecha,
            t.asunto_limpio, t.descripcion_limpia, t.texto_entrada_modelo,
            t.ubicacion_texto,
            d.estado, d.municipio, d.parroquia
        FROM casos c
        JOIN textos_limpios t ON t.caso_id = c.id
        LEFT JOIN direcciones d ON d.id = c.direccion_id
        WHERE t.texto_entrada_modelo IS NOT NULL
        ORDER BY c.id
    """
    rows = conn.execute(query).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def fix_json_quotes(text: str) -> str:
    text = re.sub(r"'([^']*)'\s*:\s*'([^']*)'", r'"\1": "\2"', text)
    text = re.sub(r"'([^']*)'\s*:\s*\"([^\"]*)\"", r'"\1": "\2"', text)
    text = re.sub(r'"([^"]*)"\s*:\s*\'([^\']*)\'', r'"\1": "\2"', text)
    text = re.sub(r'(?<=[{,])\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r' "\1":', text)
    return text


def parse_json_output(output: str) -> list[dict[str, Any]]:
    output = re.sub(r"^```(?:json)?\s*", "", (output or "").strip())
    output = re.sub(r"\s*```$", "", output.strip())
    try:
        result = json.loads(output)
        if isinstance(result, list):
            return result
        elif isinstance(result, dict):
            return [result]
    except json.JSONDecodeError:
        pass
    try:
        fixed_output = fix_json_quotes(output)
        result = json.loads(fixed_output)
        if isinstance(result, list):
            log.warning("Fixed JSON with quote replacement")
            return result
        elif isinstance(result, dict):
            log.warning("Fixed JSON with quote replacement")
            return [result]
    except json.JSONDecodeError:
        pass
    log.warning("Attempting to recover from truncated JSON")
    objects = []
    
    # Scan for complete top-level objects
    depth = 0
    in_string = False
    escape_next = False
    obj_start = None
    stack: list[str] = []
    start_overall = None
    
    for i, char in enumerate(output):
        if escape_next:
            escape_next = False
            continue
        if char == '\\':
            escape_next = True
            continue
        if char == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == '{' or char == '[':
            if not stack and (char == '{' or char == '['):
                start_overall = i
            stack.append(char)
        elif char == '}' or char == ']':
            if stack:
                stack.pop()
            if not stack:
                # Top-level structure complete
                obj_str = output[start_overall:i + 1] if start_overall is not None else None
                if obj_str:
                    try:
                        result = json.loads(obj_str)
                        if isinstance(result, list):
                            objects.extend(result)
                        else:
                            objects.append(result)
                    except json.JSONDecodeError:
                        try:
                            result = json.loads(fix_json_quotes(obj_str))
                            if isinstance(result, list):
                                objects.extend(result)
                            else:
                                objects.append(result)
                        except Exception:
                            pass
    
    if objects:
        log.warning("Recovered %d complete objects from truncated JSON", len(objects))
        return objects
    
    # No complete object; try to salvage by closing open delimiters
    # Find the start of the outermost incomplete structure
    if start_overall is not None:
        tail = output[start_overall:]
        # Close any open string
        if in_string:
            tail += '"'
        # Close all open delimiters in reverse order
        for delim in reversed(stack):
            tail += "]" if delim == "[" else "}"
        try:
            result = json.loads(tail)
            if isinstance(result, list):
                objects.extend(result)
            else:
                objects.append(result)
        except json.JSONDecodeError:
            try:
                result = json.loads(fix_json_quotes(tail))
                if isinstance(result, list):
                    objects.extend(result)
                else:
                    objects.append(result)
            except Exception:
                pass
    
    if objects:
        log.warning("Recovered %d complete objects from truncated JSON", len(objects))
        return objects
        log.error("Failed to parse JSON even with recovery")
    log.error("Output (first 300 chars): %s", output[:300])
    return []


def parse_single_output(output: str, expected_codigo: str | None = None) -> dict[str, Any] | None:
    parsed = parse_json_output(output)
    dicts = [p for p in parsed if isinstance(p, dict)]
    if not dicts:
        return None
    if expected_codigo:
        for d in dicts:
            if str(d.get("codigo_caso", "")).strip() == str(expected_codigo).strip():
                return d
    return dicts[0]


# ---------------------------------------------------------------------------
# Registry canonicalization + deterministic validation/repair (fixes the
# dominant error classes in errores_clasificacion_casos.xlsx).
# ---------------------------------------------------------------------------

def _fold(text: Any) -> str:
    if text is None:
        return ""
    decomposed = unicodedata.normalize("NFD", str(text))
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", stripped.lower()).strip()


_TIPO_ALIASES = {
    "lentes": "Lentes de Montura",
    "lente": "Lentes de Montura",
    "ayudas tecnicas": "Equipos y Ayudas Técnicas",
    "equipos": "Equipos y Ayudas Técnicas",
    "infraestructura": "Infraestructura y Servicios Públicos",
    "servicios publicos": "Infraestructura y Servicios Públicos",
    "insumos": "Insumos Médicos y Quirúrgicos",
    "insumos medicos": "Insumos Médicos y Quirúrgicos",
    "examenes": "Exámenes Médicos",
    "cirugia": "Cirugía",
}

_ESPECIALIDAD_ALIASES = {
    "medicamentos": "Medicina General",
    "traumatologia": "Traumatología y Ortopedia",
    "cirugia": "Cirugía General",
    "trabajo social": "Trabajo Social",
}

_INFRA_PATTERNS = [
    r"\baguas? servidas?\b", r"\baguas? negras?\b", r"\bcloacas?\b",
    r"desbord\w*", r"tubo rot[oa]\b", r"fuga de agua",
    r"cableado electrico", r"robo\w* .*cable", r"cable\w* .*220",
    r"corriente 220", r"insuficiencias electricas", r"fallas electricas",
    r"\belectricidad\b", r"\bluminarias?\b", r"bombona de gas",
    r"cilindro de gas", r"tanque de agua", r"bomba de agua",
    r"hidroneumatico", r"fibra optica", r"linea cantv",
    r"linea telefonica", r"fumigacion", r"empotramiento",
    r"red de agua servida", r"sin (luz|agua)\b", r"totalmente oscuro",
    r"acometida", r"cometida", r"destape", r"cañeria\w*",
    r"tuberia rota|tubo partido|partio un tubo", r"colaps\w*",
    r"pozo de agua", r"\bpozo\b.{0,30}\bfalla\b", r"\bfalla\b.{0,30}\bpozo\b",
]
_FACILITY_WORDS = (
    "ambulatorio", "consultorio", "cdi", "cpt", "hospital",
    "centro de salud", "clinica popular",
)
_CLINICAL_WORDS = (
    "oftalmolog", "cardiolog", "catarat", "protes", "eco ", "holter",
    "resonancia", "perfil 20", "rayos x", "trombosis", "hernia",
    "dolor", "sintoma", "enferm", "operac", "cirugia", "consulta",
    "medicamento", "examen", "nefro", "apendic", "vesicula",
)


def _canonical_maps(registry: dict[str, Any]):
    tipos = { _fold(t): t for t in registry.get("tipos", []) }
    for alias, canon in _TIPO_ALIASES.items():
        if canon in registry.get("tipos", []):
            tipos[_fold(alias)] = canon
    esps = { _fold(e): e for e in registry.get("especialidades", []) }
    for alias, canon in _ESPECIALIDAD_ALIASES.items():
        if canon in registry.get("especialidades", []):
            esps[_fold(alias)] = canon
    urgs = { _fold(u): u for u in registry.get("urgencia_niveles", ["Alta", "Media", "Baja"]) }
    return tipos, esps, urgs


def _default_especialidad(tipo: str, registry: dict[str, Any]) -> str:
    prefs = {
        "Infraestructura y Servicios Públicos": "Servicios Públicos e Infraestructura",
        "Prótesis Dental": "Odontología",
        "Lentes de Montura": "Oftalmología",
        "Prótesis Auditiva": "Otorrinolaringología",
        "Asistencia Social": "Trabajo Social",
        "Cirugía": "Cirugía General",
    }
    if tipo in prefs and prefs[tipo] in registry.get("especialidades", []):
        return prefs[tipo]
    allowed = [e for e in ALLOWED_ESPECIALIDADES_POR_TIPO.get(tipo, [])
               if e in registry.get("especialidades", [])]
    if "Medicina General" in allowed:
        return "Medicina General"
    return allowed[0] if allowed else (registry.get("especialidades") or ["Medicina General"])[0]


def _case_text(case_row: dict[str, Any]) -> str:
    parts = [case_row.get("asunto_limpio"), case_row.get("descripcion_limpia"),
             case_row.get("texto_entrada_modelo")]
    return " ".join(p for p in parts if p)


def _is_infra_text(folded: str) -> bool:
    if any(re.search(p, folded) for p in _INFRA_PATTERNS):
        return True
    # "limpieza" only counts as infrastructure for a facility, never dental.
    if "limpieza dental" in folded or "limpieza de dientes" in folded:
        return False
    if "limpieza" in folded or "desmalezamiento" in folded or "mantenimiento del ambulatorio" in folded:
        return any(w in folded for w in _FACILITY_WORDS) or "cuadrilla" in folded or "alcaldia" in folded
    if "bomba" in folded and any(w in folded for w in _FACILITY_WORDS):
        return True
    return False


def _is_dental_prosthesis(folded: str) -> bool:
    if not re.search(r"(protes\w*|protecis\w*)", folded):
        return False
    # "necesito prótesis" + odontología/dental/dientes anywhere in the case.
    return any(w in folded for w in ("dental", "odontolog", "diente"))


def _is_nondental_prosthesis(folded: str) -> bool:
    # Leg/knee/hip/eye prosthesis: never Prótesis Dental (audit 999 batch).
    if _is_dental_prosthesis(folded):
        return False
    if not re.search(r"(protes\w*|protecis\w*)", folded):
        return False
    return _has_any_term(folded, _NONDENTAL_PROSTHESIS_TERMS)


def _contains_term(folded: str, term: str) -> bool:
    # Substring match for stems, word-boundary match for short terms.
    # Prevents traps like "tos" matching inside "medicamentos".
    if len(term) <= 4:
        return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", folded) is not None
    return term in folded


def _has_any_term(folded: str, terms) -> bool:
    return any(_contains_term(folded, t) for t in terms)


_SYMPTOM_WORDS = ("mareo", "mareos", "dolor", "fiebre", "sangrado",
                  "vomito", "diarrea")


def _has_clinical_symptoms(folded: str) -> bool:
    if _has_any_term(folded, _SYMPTOM_WORDS):
        return True
    if _contains_term(folded, "sed") and _has_any_term(
            folded, ("orinadera", "orina mucho", "poliuria", "sed intensa")):
        return True
    if ("bajando" in folded or "subiendo" in folded) and "tension" in folded:
        return True
    return False


_CARDIO_STUDY_TERMS = ("valoracion cardiovascular", "examen de esfuerzo",
                       "prueba de esfuerzo", "holter", "ecocardiograma",
                       "eco cardiograma", "electrocardiograma")


def _is_cardiovascular_workup(folded: str, principal_tipo: str) -> bool:
    # A concrete cardiovascular study/valuation was requested; a medication
    # request mentioning cardiopathy is NOT a workup (Excel IT-9987334).
    if principal_tipo == "Medicamentos":
        return False
    return _has_any_term(folded, _CARDIO_STUDY_TERMS)


_SPECIFIC_TERMS = (
    "oftalmolog", "cardiolog", "odontolog", "dental", "diente", "muela",
    "protes", "catarat", "ojo", "vista", "vision", "lentes", "auditiv",
    "holter", "resonancia", "perfil 20", "rayos x", "ecocardiograma",
    "eco cardiograma", "electroencefalograma", "trombosis", "hernia",
    "fractura", "quiste", "tumor", "nefro", "apendic", "vesicula",
    "mare", "sed intensa", "sed orinadera", "orinadera", "poliuria",
    "dolor", "fiebre", "tos", "asma", "diabet", "hipertension",
    "tension arterial", "bajando", "subiendo", "sangrado", "vomito",
    "diarrea", "colostomia", "anticoncept", "embaraz", "parto",
    "laboratorio", "arritmia", "coronario", "cardiopatia", "isquem",
    "infarto", "psiquiatr", "dermat",
    "ginecolog", "urolog", "neurolog", "traumat", "articular",
    "rodilla", "hombro", "columna", "cuello", "garganta", "oido",
    "herida", "quemadura", "accidente", "caida", "golpe",
    # Audit 999-case batch: stems that must count as concrete evidence.
    # "prostat" (not "prostata") so prostatica/prostatico also match.
    "prostat", "marcapaso", "marca pasos", "cateterismo", "valvula",
    "convuls", "epilep", "acv", "cerebrovascular", "retina",
    "encefalograma", "endoscop", "colonoscopia", "esofag", "manometr",
    "gastroenterolog", "nefrolog", "dialisis", "tiroides", "nebulizador",
    "radioterap", "quimioterap", "cancer", "aparato auditivo",
    # Reprocesado audit: named concrete needs that must block the
    # "No determinada" catch-all.
    "presion arterial", "hematologia", "parkinson",
    "craneal", "craneotom", "tomografia", "rayo x", "venosa", "venoso",
    "arterial", "pulmon", "transfus", "aplasi", "anemi",
)
_EYE_TERMS = ("oftalmolog", "catarat", "ojo", "vista", "vision",
              "lentes", "lente", "ceguera", "tirigio", "mirar", "retina")
_DENTAL_TERMS = ("odontolog", "dental", "diente", "muela", "protes",
                 "protecis", "encia", "caries", "corona dental")
_CARDIO_TERMS = ("arritmia", "cardiopatia", "coronario", "holter",
                 "ecocardiograma", "eco cardiograma", "electrocardiograma",
                 "prueba de esfuerzo", "examen de esfuerzo",
                 "valoracion cardiovascular", "insuficiencia cardiaca",
                 "sindrome coronario", "marcapaso", "marca pasos",
                 "cateterismo", "valvula mitral", "valvula cardiaca",
                 "valvulopatia")
# Acute coronary syndrome: life risk, Alta by definition (audit #94 SCA IMSEST).
_ACUTE_CARDIO_TERMS = ("sindrome coronario agudo", "sindrome coronario",
                       "coronario agudo", "infarto", "imsest",
                       "elevacion del st")
_JOINT_TERMS = ("articular", "rodilla", "hombro", "cadera", "columna",
                "reumat", "articulaciones")
_NEURO_TERMS = ("neurolog", "encefalograma", "convuls", "epilep",
                "cerebrovascular", "cerebro vascular", "cerebral", "acv",
                "ictus", "craneal", "parkinson", "asperger", "autis",
                "demencia", "alzheimer", "migraña", "migrana", "cefalea",
                "cervicalgia", "electromiografia")
_GI_TERMS = ("gastroenterolog", "endoscop", "colonoscopia", "manometr",
             "esofag", "gastroscopia", "colon")
_NEPHRO_TERMS = ("nefrolog", "dialisis", "insuficiencia renal",
                 "enfermedad renal")
_DERM_TERMS = ("dermatolog", "dermatitis", "psoriasis", "eczema",
               "lesion cutanea", "lunar sospechoso", "melanoma")
_ENDOCRINO_TERMS = ("endocrinolog", "tiroides", "hipotiroidismo",
                    "hipertiroidismo", "diabetes", "insulina")
_PSIQ_TERMS = ("psiquiatr", "esquizofrenia", "bipolar", "psicosis")
_URO_TERMS = ("litiasis", "litisis", "urolog", "prostat", "rinon",
              "vejiga", "urinari", "testicul")
_VASC_TERMS = ("trombo", "vascular", "aterosclerosis", "aneurisma",
               "varice", "circulacion", "venosa", "venoso", "venosas")
_GYN_TERMS = ("ginecolog", "embaraz", "parto", "cesarea", "anticoncept",
              "implante subdermico", "ovario", "uter", "mamografia",
              "endometrio", "mioma", "esterilizacion")
_ONCO_TERMS = ("oncolog", "cancer", "carcinoma", "metastasis")
_HEMATO_TERMS = ("transfus", "tranfunc", "aplasi", "anemi", "hemoglobin",
                 "plaquet", "coagulac", "medula osea", "bolsa de sangre",
                 "bolsas de sangre")
_FARMACO_TERMS = ("amoxicilina", "ibuprofeno", "insulina", "paracetamol",
                  "acetaminof", "aspirina", "metformina", "losartan",
                  "enalapril", "omeprazol", "diclofenac", "tramadol",
                  "prednisona", "salbutamol", "penicilina", "antibiotic",
                  "hydrocortisona", "hidrocortisona", "voltaren",
                  "novalgina", "dipirona")
# Prosthesis NOT dental: body parts that must leave Prótesis Dental.
_NONDENTAL_PROSTHESIS_TERMS = ("pierna", "rodilla", "cadera", "brazo",
                               "miembro", "ocular")


def _revision_reason(case_row: dict[str, Any], folded: str) -> str | None:
    """Specific review reason behind requiere_revision (None = confident).

    Each branch names the exact missing datum so a human reviewer can
    prioritize, instead of one generic "insufficient information" text.
    """
    desc = (case_row.get("descripcion_limpia") or "").strip()
    if not folded.strip():
        return "Texto vacío o solo asunto: no hay descripción para clasificar"
    # Concrete domain needs classify confidently even when short or phrased
    # without clinical vocabulary (infrastructure services, dental
    # prosthesis, colostomy supplies): revision would be false noise.
    if _is_infra_text(folded) or _is_dental_prosthesis(folded) or "colostomia" in folded:
        return None
    if len(desc.split()) < 4:
        # A two-word case can still be perfectly clear ("Protecis dental",
        # "Cirugia de Cataratas"): flag only when no concrete need is named
        # beyond a bare specialty word ("oftalmologia jose delgado").
        concrete_need = ("protes", "catarat", "holter", "resonancia",
                         "perfil 20", "rayos x", "lentes", "hernia",
                         "fractura", "dolor", "fiebre", "colostomia",
                         "dental", "tension")
        if not _has_any_term(folded, concrete_need):
            return "Descripción demasiado breve para determinar la necesidad"
        return None
    # "necesito operarme" without naming organ/procedure. Urgent/emergency
    # surgery after an accident is a clear need even without a named organ.
    # (Checked before the generic-terms branch so this case #8 reason wins.)
    if any(w in folded for w in ("operarme", "operacion", "intervencion quirurgica")) \
            and not _has_any_term(folded, (
                "hernia", "catarat", "fractura", "tumor", "quiste", "nefro",
                "apendic", "vesicula", "prostat", "tirigio", "amigdala",
                "tirogloso", "colesteatom", "coleastoma", "ojo", "columna",
                "rodilla", "vista", "vision", "retina", "marcapaso",
                "cateterismo", "valvula", "endoscop", "lente", "endometrio", "vejiga", "mioma",
                "ovar", "esteriliz", "muela")) \
            and "urgen" not in folded and "emergencia" not in folded:
        return "Pide operarse sin indicar qué operación ni órgano"
    # "los siguientes estudios" announced but never listed. (Checked before
    # the generic-terms branch: that text names no study, but the salient
    # defect is the missing list, not the vocabulary.)
    if re.search(r"siguientes (estudios|examenes)", folded) \
            and not _has_any_term(folded, _CARDIO_STUDY_TERMS + (
                "resonancia", "perfil 20", "rayos x", "tomografia",
                "mamografia", "electroencefalograma")):
        return "Anuncia estudios/exámenes que no llegan a listarse"
    # "acudir a un especialista" without naming which specialty. (Before the
    # generic-terms branch: "especialista" itself is not a specific term,
    # but the salient defect is the unnamed specialty.)
    specialty_stems = ("oftalmolog", "cardiolog", "odontolog", "ginecolog",
                       "urolog", "neurolog", "traumat", "dermat", "psiquiatr",
                       "pediatra", "reumat", "oncolog")
    if "especialista" in folded and not _has_any_term(folded, specialty_stems):
        return "Pide un especialista sin indicar de qué área"
    # Explicit medication request/list is concrete (audit #86: Omega3,
    # complejo B, risperidona...): formulations named = classifiable.
    if "medicamento" in folded or "medicinas" in folded \
            or sum(folded.count(m) for m in ("capsulas", "jarabe", "suspension",
                                             "tabletas", "comprimidos")) >= 2:
        return None
    # Generic specialist/study request without naming specialty, symptom,
    # anatomy or concrete study cannot be classified with certainty.
    if not _has_any_term(folded, _SPECIFIC_TERMS):
        return ("Describe síntomas o una petición genérica sin indicar la necesidad "
                "concreta (especialidad, síntoma o acción)")
    return None


def _needs_revision(case_row: dict[str, Any], folded: str) -> bool:
    return _revision_reason(case_row, folded) is not None


def _repair_especialidad_por_evidencia(cat: dict[str, Any], folded: str,
                                       registry: dict[str, Any]) -> None:
    """Fix specialty defaults (e.g. Oftalmología) when the text has no eye
    evidence, and apply strong clinical keyword evidence. Logged by caller."""
    tipo = cat.get("tipo", "")
    esp = cat.get("especialidad", "")
    detalle = _fold(cat.get("detalle_exacto", ""))
    texto = folded + " " + detalle
    allowed = [e for e in ALLOWED_ESPECIALIDADES_POR_TIPO.get(tipo, [])
               if e in registry.get("especialidades", [])]

    def _set(nueva: str) -> bool:
        # Returns True when the specialty is handled (allowed for this tipo,
        # whether or not it changed). False lets the caller fall through to
        # the tipo default instead of stranding an arbitrary/ND specialty
        # behind an early return (malla craneal filed under Insumos).
        if nueva in allowed and nueva != esp:
            log.warning("especialidad %r -> %r por evidencia textual (tipo %s)",
                        esp, nueva, tipo)
            cat["especialidad"] = nueva
        return nueva in allowed

    if esp == "Oftalmología" and not any(w in texto for w in _EYE_TERMS):
        if any(w in texto for w in _CARDIO_TERMS):
            _set("Cardiología")
        elif _has_any_term(texto, _NEURO_TERMS):
            _set("Neurología")
        elif _has_any_term(texto, _GI_TERMS):
            _set("Gastroenterología")
        elif _has_any_term(texto, _NEPHRO_TERMS):
            _set("Nefrología")
        elif any(w in texto for w in _JOINT_TERMS):
            _set("Traumatología y Ortopedia")
        elif "hernia" in texto:
            _set("Cirugía General")
        else:
            _set("Medicina General" if "Medicina General" in allowed
                 else _default_especialidad(tipo, registry))
        return
    if esp == "Odontología" and not any(w in texto for w in _DENTAL_TERMS):
        _set(_default_especialidad(tipo, registry))
        return
    if any(w in texto for w in _CARDIO_TERMS) and esp != "Cardiología":
        _set("Cardiología")
        return
    # Strong specialty evidence in the text beats a generic default.
    # Reprocesado audit: order matters. Neurología/Ginecología go BEFORE
    # Urología so incidental uro terms ("vejiga" in an endometrial biopsy,
    # "vascular" in "cerebro vascular") cannot steal neurological/gyn cases.
    if _has_any_term(texto, _NEURO_TERMS):
        if _set("Neurología"):
            return
    if _has_any_term(texto, _GYN_TERMS):
        if _set("Ginecología y Obstetricia"):
            return
    if _has_any_term(texto, _NEPHRO_TERMS):
        if _set("Nefrología"):
            return
    # Urología: strong uro-anatomy terms always count. Bare "litiasis" is
    # urology UNLESS vesicular (gallbladder), which is general surgery.
    if _has_any_term(texto, ("prostat", "rinon", "vejiga", "urinari",
                              "testicul", "urolog")):
        if _set("Urología"):
            return
    if _has_any_term(texto, ("litiasis", "litisis")):
        if _set("Cirugía General" if "vesicul" in texto else "Urología"):
            return
    if _has_any_term(texto, _ONCO_TERMS):
        if _set("Oncología"):
            return
    if _has_any_term(texto, _HEMATO_TERMS):
        if _set("Hematología"):
            return
    # Molar/tooth extraction is dentistry, not general surgery.
    if _has_any_term(texto, ("muela", "sacar muela", "extraccion dental")):
        if _set("Odontología"):
            return
    if any(w in texto for w in ("tirogloso", "colesteatom", "coleastoma",
                                "oido", "amigdala")):
        if _set("Otorrinolaringología"):
            return
    if _has_any_term(texto, _GI_TERMS):
        if _set("Gastroenterología"):
            return
    if _has_any_term(texto, _DERM_TERMS):
        if _set("Dermatología"):
            return
    if _has_any_term(texto, _ENDOCRINO_TERMS):
        if _set("Endocrinología"):
            return
    if _has_any_term(texto, _PSIQ_TERMS):
        if _set("Psiquiatría"):
            return
    if esp in ("Medicina General", "No determinada") \
            and _has_any_term(texto, _VASC_TERMS):
        if _set("Medicina Vascular"):
            return
    if esp in ("Medicina General", "Traumatología y Ortopedia",
               "No determinada") \
            and _has_any_term(texto, ("reumat", "artritis", "articulares",
                                     "articulaciones", "dolencias articulares")):
        if _set("Reumatología"):
            return
    if esp in ("Medicina General", "No determinada") \
            and any(w in texto for w in _EYE_TERMS):
        if _set("Oftalmología"):
            return
    # Joint/spine evidence wins over an unsupported assigned specialty
    # regardless of which one was assigned (spine MRI was landing in
    # Neurología/No determinada). Orbital eye cases keep Oftalmología.
    if _has_any_term(texto, ("rodilla", "hombro", "cadera", "columna",
                             "fractura")) \
            and not (esp == "Oftalmología"
                     and any(w in texto for w in _EYE_TERMS)):
        if _set("Traumatología y Ortopedia"):
            return
    if "hernia" in texto and tipo == "Cirugía":
        if _set("Cirugía General"):
            return
    # No evidence for the assigned specialty: never keep an arbitrary
    # specialty (audit: encephalograms in Urología, knee MRI in Vascular).
    # Reprocesado audit: "No determinada" only when the text names NO
    # diagnosis/organ/study at all; with a concrete need named, fall back
    # to the tipo default instead (the catch-all saturated human review).
    _evidence = {
        "Urología": _URO_TERMS,
        "Medicina Vascular": _VASC_TERMS,
        "Ginecología y Obstetricia": _GYN_TERMS,
        "Gastroenterología": _GI_TERMS,
        "Nefrología": _NEPHRO_TERMS,
        "Dermatología": _DERM_TERMS,
        "Endocrinología": _ENDOCRINO_TERMS,
        "Psiquiatría": _PSIQ_TERMS,
        "Neurología": _NEURO_TERMS,
        "Oncología": _ONCO_TERMS,
        "Hematología": _HEMATO_TERMS,
    }
    # Also rescue an already-assigned "No determinada": with a concrete
    # need named it is just as arbitrary as any unsupported specialty.
    _sin_evidencia = esp == "No determinada" or (
        esp in _evidence and not _has_any_term(texto, _evidence[esp]))
    if _sin_evidencia:
        if _has_any_term(texto, _SPECIFIC_TERMS):
            _set(_default_especialidad(tipo, registry))
        else:
            _set("No determinada" if "No determinada" in allowed
                 else _default_especialidad(tipo, registry))


def _clean_detalle(detalle: str) -> str:
    """Privacy/length guard for detalle_exacto: strip IDs, person names of
    minors and leading proper names, then truncate to 100 chars."""
    text = " ".join(str(detalle or "").split())
    text = re.sub(r"\bV-?\d{7,}\b", "", text)
    text = re.sub(r"\b\d{7,}\b", "", text)
    # Reprocesado audit privacy gaps: full names run to 4+ words, surnames
    # hide behind "de <Apellido>", and names arrive in ALL CAPS. A name
    # token is Capitalized-word OR an all-caps word of 2+ letters.
    _tok = r"(?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+|[A-ZÁÉÍÓÚÑ]{2,})"
    name_pat = _tok + r"(?:\s+" + _tok + r"){1,4}(?:\s+de\s+" + _tok + r")?"
    name_one = _tok + r"(?:\s+" + _tok + r"){0,4}(?:\s+de\s+" + _tok + r")?"
    # Honorific/role + name ("Señor Romel Murga con...", "Paciente Ángel
    # Villalba con...", "Sra. Ysmelda necesita..."): the 999-case audit
    # found names surviving because the old patterns only covered
    # "<name> necesita" and "<name> niño/menor".
    text = re.sub(
        rf"\b(?:[Ss]eñor|[Ss]enor|[Ss]eñora|[Ss]enora|[Ss][Rr]\.?|[Ss]ra\.?|"
        rf"[Dd]on|[Dd]oña|[Pp]aciente|[Ii]nfante|[Nn]iñ[oa]|[Mm]enor|"
        rf"[Bb]eb[eé])\s+(?:{name_one})\b",
        "el paciente", text)
    # Orphaned surname left behind a replacement ("el paciente de Romero"):
    # the honorific pattern consumed the given names but not the surname.
    text = re.sub(rf"\b(el paciente)\s+de\s+{_tok}\b", r"\1", text)
    # "<name> con/necesita/presenta..." without honorific.
    text = re.sub(
        rf"\b(?:{name_pat})\s+(con|necesita|presenta|requiere|solicita|tiene)\b",
        r"El paciente \1", text)
    # "para <Name>" ("...catarata para Wilfredo Acosta").
    text = re.sub(
        rf"\b[Pp]ara\s+(?:{name_one})\b(?=\s*(?:[,.]|$|que|con|por|con\s))",
        "para el paciente", text)
    text = re.sub(
        rf"\b(?:{name_pat})\s*,?\s*(?:niñ[oa]|menor|infante)(?:\s+de\s+(?:edad|\d+\s+años))?\b",
        "el paciente", text)
    text = re.sub(
        rf"\b(?:{name_pat})\s+(necesita|presenta|requiere|solicita)\b",
        r"El paciente \1", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;")
    if len(text) > 100:
        cut = text[:100]
        text = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return text.strip()


def _is_generic_operation_request(folded: str) -> bool:
    """'necesito operarme' with no named organ/procedure and no urgency:
    the needed surgery cannot be determined from the text."""
    return (any(w in folded for w in ("operarme", "operacion"))
            and not _has_any_term(folded, (
                "hernia", "catarat", "fractura", "tumor", "quiste", "nefro",
                "apendic", "vesicula", "prostat", "tirigio", "amigdala",
                "tirogloso", "colesteatom", "coleastoma", "ojo", "vista",
                "vision", "retina", "marcapaso", "cateterismo", "valvula",
                "endoscop", "lente", "endometrio", "vejiga", "mioma",
                "ovar", "esteriliz", "muela"))
            and "urgen" not in folded and "emergencia" not in folded)


def _ensure_principal(categorias: list[dict[str, Any]], tipo: str,
                      especialidad: str, detalle: str) -> list[dict[str, Any]]:
    """Make (tipo, especialidad) the single principal category."""
    for cat in categorias:
        cat["es_principal"] = False
    for cat in categorias:
        if cat.get("tipo") == tipo:
            cat["especialidad"] = especialidad
            if not cat.get("detalle_exacto"):
                cat["detalle_exacto"] = detalle[:100]
            cat["es_principal"] = True
            categorias.remove(cat)
            categorias.insert(0, cat)
            return categorias
    categorias.insert(0, {
        "tipo": tipo, "especialidad": especialidad,
        "detalle_exacto": (detalle or "")[:100], "es_principal": True,
    })
    return categorias


def validate_and_repair_classification(
    item: dict[str, Any],
    case_row: dict[str, Any],
    category_registry: dict[str, Any],
) -> dict[str, Any]:
    """Canonicalize against the registry and repair known error classes.

    Preserves the output contract (codigo_caso, urgencia, categorias,
    sugerencias) and adds the optional requiere_revision flag.
    Repairs are deterministic and logged, never silent.
    """
    tipos_map, esps_map, urgs_map = _canonical_maps(category_registry)
    codigo = case_row.get("codigo_caso") or item.get("codigo_caso") or ""
    texto = _case_text(case_row)
    folded = _fold(texto)

    urgencia_raw = _fold(item.get("urgencia", "Media"))
    urgencia = urgs_map.get(urgencia_raw, "Media")
    if urgencia_raw and urgencia_raw not in urgs_map:
        log.warning("%s: urgencia inválida %r -> Media", codigo, item.get("urgencia"))

    categorias: list[dict[str, Any]] = []
    for raw in item.get("categorias") or []:
        if not isinstance(raw, dict):
            continue
        tipo = tipos_map.get(_fold(raw.get("tipo", "")))
        if tipo is None:
            log.warning("%s: tipo fuera de catálogo %r descartado", codigo, raw.get("tipo"))
            continue
        especialidad = esps_map.get(_fold(raw.get("especialidad", "")))
        allowed = [e for e in ALLOWED_ESPECIALIDADES_POR_TIPO.get(tipo, [])
                   if e in category_registry.get("especialidades", [])]
        if especialidad is None or (allowed and especialidad not in allowed):
            repaired = _default_especialidad(tipo, category_registry)
            log.warning("%s: especialidad %r inválida para %s -> %s",
                        codigo, raw.get("especialidad"), tipo, repaired)
            especialidad = repaired
        detalle = _clean_detalle(str(raw.get("detalle_exacto") or ""))
        # Reprocesado audit: a detalle that merely copies the asunto adds
        # no information (93 cases); rebuild it from the description.
        _asunto_fold = _fold(case_row.get("asunto_limpio") or "")
        if _asunto_fold and _fold(detalle) == _asunto_fold:
            _desde_desc = _clean_detalle(
                str(case_row.get("descripcion_limpia") or ""))
            if _desde_desc and _fold(_desde_desc) != _asunto_fold:
                detalle = _desde_desc
        categorias.append({
            "tipo": tipo, "especialidad": especialidad,
            "detalle_exacto": detalle,
            "es_principal": bool(raw.get("es_principal", False)),
        })

    for _cat in categorias:
        _repair_especialidad_por_evidencia(_cat, folded, category_registry)

    # Fallback detalle comes from the DESCRIPTION, never the asunto
    # (15-dec audit: repair-inserted principals copied the asunto, 76 cases).
    detalle_fallback = _clean_detalle(
        case_row.get("descripcion_limpia") or "")[:80] or (
        case_row.get("asunto_limpio")
        or (texto.strip().splitlines() or [""])[0])[:100]
    if not categorias:
        tipo_fallback = ("Consulta Medica"
                         if "Consulta Medica" in category_registry.get("tipos", [])
                         else category_registry["tipos"][0])
        categorias = [{
            "tipo": tipo_fallback,
            "especialidad": _default_especialidad(tipo_fallback, category_registry),
            "detalle_exacto": detalle_fallback, "es_principal": True,
        }]

    _detalle_todas = _fold(" ".join(c.get("detalle_exacto", "") for c in categorias))
    _tensiometro_inventado = (
        "tensiometro" in _detalle_todas
        and "tensiometro" not in folded
        and categorias[0]["tipo"] == "Insumos Médicos y Quirúrgicos"
        and "tension" in folded
    )

    # Domain repairs (priority: generic operation > infrastructure >
    # cardiovascular workup > contraceptive implant > colostomy supplies >
    # dental prosthesis > lenses/cita reclassification > invented
    # equipment > symptoms).
    if _is_generic_operation_request(folded):
        log.warning("%s: operacion generica sin organo -> Consulta generica, sin diagnostico supuesto", codigo)
        # Clear ANY invented secondaries: the text names no organ/procedure,
        # so a plain Consulta is the only honest principal.
        categorias = _ensure_principal(
            categorias, "Consulta Medica",
            _default_especialidad("Consulta Medica", category_registry),
            "Información insuficiente: el texto no indica la necesidad solicitada")
        categorias = [categorias[0]]
        categorias[0]["detalle_exacto"] = \
            "Información insuficiente: el texto no indica la necesidad solicitada"
    elif _is_infra_text(folded):
        if not (categorias[0]["tipo"] == "Infraestructura y Servicios Públicos"
                and categorias[0]["es_principal"]):
            log.warning("%s: reparación de dominio -> Infraestructura", codigo)
        categorias = _ensure_principal(
            categorias, "Infraestructura y Servicios Públicos",
            _default_especialidad("Infraestructura y Servicios Públicos", category_registry),
            detalle_fallback)
    elif _is_cardiovascular_workup(folded, categorias[0]["tipo"]):
        log.warning("%s: estudio/valoracion cardiovascular -> Examenes Medicos/Cardiologia", codigo)
        categorias = _ensure_principal(
            categorias, "Exámenes Médicos",
            "Cardiología" if "Cardiología" in category_registry.get("especialidades", [])
            else _default_especialidad("Exámenes Médicos", category_registry),
            detalle_fallback)
        if "hernia" in folded and not any(c["tipo"] == "Cirugía" for c in categorias):
            categorias.append({
                "tipo": "Cirugía",
                "especialidad": _default_especialidad("Cirugía", category_registry),
                "detalle_exacto": detalle_fallback, "es_principal": False})
    elif "implante" in folded and _has_any_term(folded, ("subdermico", "anticoncept")):
        log.warning("%s: implante anticonceptivo -> Medicamentos/Ginecologia", codigo)
        categorias = _ensure_principal(
            categorias, "Medicamentos",
            "Ginecología y Obstetricia" if "Ginecología y Obstetricia" in category_registry.get("especialidades", [])
            else _default_especialidad("Medicamentos", category_registry),
            detalle_fallback)
    elif "colostomia" in folded:
        categorias = _ensure_principal(
            categorias, "Insumos Médicos y Quirúrgicos",
            "Cirugía General" if "Cirugía General" in category_registry.get("especialidades", [])
            else _default_especialidad("Insumos Médicos y Quirúrgicos", category_registry),
            detalle_fallback)
    elif _has_any_term(folded, ("operacion de la vista", "operacion visual",
                                "operacion en el ojo", "operacion en mi ojo",
                                "cirugia ocular", "cirugia de ojo",
                                "retina desprendida",
                                "desprendimiento de retina")):
        # Audit: "operación de la vista" must reach Cirugía/Oftalmología,
        # not the generic-operation Consulta/Medicina General.
        log.warning("%s: operacion de la vista -> Cirugia/Oftalmologia", codigo)
        categorias = _ensure_principal(
            categorias, "Cirugía",
            "Oftalmología"
            if "Oftalmología" in category_registry.get("especialidades", [])
            else _default_especialidad("Cirugía", category_registry),
            detalle_fallback)
    elif _has_any_term(folded, ("vesicul",)) \
            and _has_any_term(folded, ("operac", "operar", "cirug",
                                      "intervencion")):
        # 15-dec audit: "necesito operarme, colitis vesicular" is a surgical
        # request (Cirugía/Cirugía General), not Exámenes/Medicina General.
        log.warning("%s: vesicula con operacion pedida -> Cirugia General", codigo)
        categorias = _ensure_principal(
            categorias, "Cirugía",
            "Cirugía General"
            if "Cirugía General" in category_registry.get("especialidades", [])
            else _default_especialidad("Cirugía", category_registry),
            detalle_fallback)
    elif _has_any_term(folded, ("aparato auditivo", "protesis auditiva",
                                "auxiliar auditivo", "audifono")):
        # Hearing aid named explicitly: its own tipo, never Cirugía.
        log.warning("%s: aparato auditivo -> Prótesis Auditiva", codigo)
        categorias = _ensure_principal(
            categorias, "Prótesis Auditiva",
            "Otorrinolaringología"
            if "Otorrinolaringología" in category_registry.get("especialidades", [])
            else _default_especialidad("Prótesis Auditiva", category_registry),
            detalle_fallback)
    elif _is_nondental_prosthesis(folded):
        # Leg/knee/hip prosthesis -> Traumatología; ocular -> Oftalmología.
        _esp_prot = ("Oftalmología"
                     if _has_any_term(folded, ("ocular", "ojo"))
                     else "Traumatología y Ortopedia")
        # 15-dec audit: a limb/eye prosthesis pedido is an aid, not a
        # generic Consulta — Equipos y Ayudas Técnicas (Traumatología /
        # Oftalmología are allowed there). Consulta only when the text
        # actually asks for consulta/cita/revisión; Cirugía only when it
        # asks to operate/implant.
        if _has_any_term(folded, ("cirugia", "operacion",
                                  "intervencion", "implante")):
            _tipo_prot = "Cirugía"
        elif _has_any_term(folded, ("consulta", "cita", "revision",
                                    "evaluacion", "valoracion")):
            _tipo_prot = "Consulta Medica"
        elif "Equipos y Ayudas Técnicas" in category_registry.get(
                "tipos", []):
            _tipo_prot = "Equipos y Ayudas Técnicas"
        else:
            _tipo_prot = "Consulta Medica"
        log.warning("%s: prótesis no dental -> %s/%s", codigo, _tipo_prot, _esp_prot)
        categorias = _ensure_principal(
            categorias, _tipo_prot,
            _esp_prot if _esp_prot in category_registry.get("especialidades", [])
            else _default_especialidad(_tipo_prot, category_registry),
            detalle_fallback)
    elif _is_dental_prosthesis(folded):
        if categorias[0]["tipo"] != "Prótesis Dental":
            log.warning("%s: reparación -> Prótesis Dental", codigo)
        categorias = _ensure_principal(
            categorias, "Prótesis Dental",
            _default_especialidad("Prótesis Dental", category_registry),
            detalle_fallback)
    elif categorias[0]["tipo"] in ("Consulta Medica",
                                   "Equipos y Ayudas Técnicas") \
            and _has_any_term(folded, ("lente", "lentes", "gafas",
                                      "anteojos")) \
            and _has_any_term(folded, ("necesito", "amerito", "solicito",
                                      "falta de", "pido", "comprar")):
        # Reprocesado audit: a lens request misfiled as generic equipment
        # (SP-8978302) must also reach Lentes de Montura.
        log.warning("%s: pide lentes -> Lentes de Montura", codigo)
        categorias = _ensure_principal(
            categorias, "Lentes de Montura",
            _default_especialidad("Lentes de Montura", category_registry),
            detalle_fallback)
    elif categorias[0]["tipo"] in ("Medicamentos",
                                  "Insumos Médicos y Quirúrgicos",
                                  "Exámenes Médicos") \
            and _has_any_term(folded, ("lente", "gafas", "anteojos")) \
            and _has_any_term(folded, ("necesito", "amerito", "solicito",
                                      "solicita", "requiero", "requiere",
                                      "falta de", "pido", "comprar",
                                      "ayuda para")) \
            and not _has_any_term(folded, ("tensiometro", "glucometro",
                                           "panal", "vacuna", "pastilla",
                                           "jarabe", "ampolla", "tableta",
                                           "capsula", "medicament",
                                           "medicina", "silla de ruedas",
                                           "muleta", "baston", "ecos",
                                           "ecografia", "resonancia",
                                           "perfil 20", "examen", "estudio")):
        # 15-dec remanentes: sole concrete need is lenses but filed as
        # Medicamentos/Insumos/Exámenes (IT-9727431). Sole need => keep
        # only the repaired principal; the misfiled cat is not a real
        # second need. Multi-need cases fall to the secondary rule below.
        log.warning("%s: lentes como unica necesidad mal archivada -> Lentes de Montura", codigo)
        categorias = _ensure_principal(
            categorias, "Lentes de Montura",
            _default_especialidad("Lentes de Montura", category_registry),
            detalle_fallback)
        categorias = categorias[:1]
    elif categorias[0]["tipo"] == "Consulta Medica" \
            and _has_any_term(folded, ("medicamento", "medicinas")) \
            and _has_any_term(folded, ("solicito", "necesito", "requiero",
                                      "pido", "solicitud")):
        # Reprocesado audit: the requested action defines the tipo. A drug
        # request ("solicitud de medicamentos" + named fármacos) filed as
        # Consulta by pathology (epilepsy) must go to Medicamentos.
        log.warning("%s: pide medicamentos -> Medicamentos", codigo)
        _esp_med = (categorias[0]["especialidad"]
                    if categorias[0]["especialidad"]
                    in ALLOWED_ESPECIALIDADES_POR_TIPO.get("Medicamentos", [])
                    else _default_especialidad("Medicamentos",
                                               category_registry))
        categorias = _ensure_principal(
            categorias, "Medicamentos", _esp_med, detalle_fallback)
    elif categorias[0]["tipo"] == "Cirugía" \
            and _has_any_term(folded, ("cita", "revision", "evaluacion")) \
            and not _has_any_term(folded, ("operacion", "cirugia", "intervencion",
                                           "operarme", "operado", "operada")):
        log.warning("%s: pide cita/revision sin procedimiento -> Consulta Medica", codigo)
        _esp_consulta = (categorias[0]["especialidad"]
                         if categorias[0]["especialidad"] in ALLOWED_ESPECIALIDADES_POR_TIPO.get("Consulta Medica", [])
                         else _default_especialidad("Consulta Medica", category_registry))
        categorias = _ensure_principal(
            categorias, "Consulta Medica", _esp_consulta, detalle_fallback)
    elif _tensiometro_inventado:
        log.warning("%s: equipo inventado (tensiometro no solicitado) -> Consulta Medica", codigo)
        categorias = [c for c in categorias
                      if not ("tensiometro" in _fold(c.get("detalle_exacto", ""))
                              and c["tipo"] == "Insumos Médicos y Quirúrgicos")] or categorias
        categorias = _ensure_principal(
            categorias, "Consulta Medica",
            _default_especialidad("Consulta Medica", category_registry),
            detalle_fallback)
    elif categorias[0]["tipo"] == "Asistencia Social" and (
            _has_clinical_symptoms(folded)
            or _has_any_term(folded, (
                "lente", "radioterap", "quimioterap", "cancer",
                "nebulizador", "odontolog", "dental", "protes", "catarat",
                "oftalmolog", "cardiolog", "cirugia", "operacion",
                "medicamento", "insulina", "dialisis", "marcapaso",
                "hernia", "fractura", "esteriliz"))):
        # Audit 999 batch: "no tengo recursos" is context, not the tipo.
        # Route to the concrete medical need named in the text; the old
        # symptoms-only rule let lentes/radioterapia/nebulizador stay social.
        log.warning("%s: asistencia social con necesidad medica nombrada -> tipo concreto", codigo)
        if _has_any_term(folded, ("lente", "lentes")):
            _dest = ("Lentes de Montura", "Oftalmología")
        elif _has_any_term(folded, ("radioterap", "quimioterap")):
            _dest = ("Consulta Medica", "Oncología")
        elif "nebulizador" in folded:
            _dest = ("Equipos y Ayudas Técnicas", "Medicina General")
        elif _has_any_term(folded, ("odontolog", "dental")):
            _dest = ("Consulta Medica", "Odontología")
        elif any(w in folded for w in _EYE_TERMS):
            _dest = (("Cirugía" if _has_any_term(
                        folded, ("operacion", "cirugia")) else "Consulta Medica"),
                     "Oftalmología")
        elif any(w in folded for w in _CARDIO_TERMS):
            _dest = ("Consulta Medica", "Cardiología")
        elif "esteriliz" in folded:
            _dest = ("Cirugía", "Ginecología y Obstetricia")
        elif _has_any_term(folded, ("medicamento", "medicina", "insulina")):
            _dest = ("Medicamentos", "Medicina General")
        else:
            _dest = ("Consulta Medica",
                     _default_especialidad("Consulta Medica", category_registry))
        categorias = _ensure_principal(
            categorias, _dest[0],
            _dest[1] if _dest[1] in category_registry.get("especialidades", [])
            else _default_especialidad(_dest[0], category_registry),
            detalle_fallback)

    # An explicit medication request deserves a Medicamentos secondary.
    if not _is_infra_text(folded) \
            and not any(c["tipo"] == "Medicamentos" for c in categorias) \
            and re.search(r"(comprar|necesito|pido|solicito|requiero)[^.]{0,40}medicamentos", folded):
        log.warning("%s: secundaria Medicamentos por peticion explicita", codigo)
        categorias.append({
            "tipo": "Medicamentos",
            "especialidad": "Medicina General"
            if "Medicina General" in category_registry.get("especialidades", [])
            else _default_especialidad("Medicamentos", category_registry),
            "detalle_exacto": detalle_fallback, "es_principal": False})

    # Infrastructure cases must not carry unsupported Insumos/Examenes
    # secondaries (the same wrong categories, now as secondary).
    if categorias[0]["tipo"] == "Infraestructura y Servicios Públicos":
        _explicit_med = "medicamento" in folded or "medicinas" in folded
        _explicit_study = _has_any_term(
            folded, _CARDIO_STUDY_TERMS + ("resonancia", "holter", "perfil 20", "rayos x"))
        if not (_explicit_med or _explicit_study):
            _before = len(categorias)
            categorias = [categorias[0]] + [
                c for c in categorias[1:]
                if c.get("es_principal")
                or c["tipo"] not in ("Insumos Médicos y Quirúrgicos", "Exámenes Médicos")]
            if len(categorias) != _before:
                log.warning("%s: secundaria Insumos/Examenes descartada en caso de infraestructura", codigo)

    # 15-dec audit (patterns A/B): the LLM's invented prosthesis SECONDARIES
    # survive principal repairs — a leg prosthesis filed as a Prótesis
    # Dental secondary, an ocular one as Prótesis Auditiva. Suppress by
    # evidence, never touching the principal.
    if len(categorias) > 1:
        _ip = next((i for i, c in enumerate(categorias)
                    if c.get("es_principal")), 0)
        _filtradas = []
        for _i, _c in enumerate(categorias):
            if _i != _ip and _c.get("tipo") == "Prótesis Dental" \
                    and _is_nondental_prosthesis(folded):
                log.warning("%s: secundaria Prótesis Dental contradictoria descartada", codigo)
                continue
            if _i != _ip and _c.get("tipo") == "Prótesis Auditiva" \
                    and _has_any_term(folded, ("ocular", "ojo")) \
                    and not _has_any_term(folded, ("auditiv", "oido",
                                                   "escuchar", "sordera",
                                                   "audifono")):
                log.warning("%s: secundaria Prótesis Auditiva ocular contradictoria descartada", codigo)
                continue
            _filtradas.append(_c)
        categorias = _filtradas

    # Final anti-copy pass: repairs above may have inserted a principal
    # whose detalle came from the fallback; never leave detalle == asunto.
    _asunto_txt = case_row.get("asunto_limpio") or ""
    if _asunto_txt:
        _desc_det = _clean_detalle(case_row.get("descripcion_limpia") or "")
        for _c in categorias:
            if _fold(_c.get("detalle_exacto", "")) == _fold(_asunto_txt) \
                    and _desc_det \
                    and _fold(_desc_det) != _fold(_asunto_txt):
                _c["detalle_exacto"] = _desc_det

    # Reprocesado audit: Trabajo Social as a secondary outside social cases
    # is noise (it even appeared on infrastructure cases).
    if categorias and categorias[0]["tipo"] != "Asistencia Social":
        _sin_ts = [categorias[0]] + [
            c for c in categorias[1:]
            if c.get("especialidad") != "Trabajo Social"]
        if len(_sin_ts) != len(categorias):
            log.warning("%s: secundaria Trabajo Social descartada en tipo no social", codigo)
            categorias = _sin_ts

    # 15-dec remanentes: explicit lens / medication requests absorbed into
    # another tipo (single-category cases). Append ONE secondary by strict
    # pedido evidence; guards exclude eye-surgery contexts (retina /
    # cataract / intraocular lens mentions are not Lentes de Montura).
    _principal_actual = next(
        (c for c in categorias if c.get("es_principal")),
        categorias[0] if categorias else {})
    _tipos_presentes = {c.get("tipo") for c in categorias}
    _verbos_pedido = ("necesito", "amerito", "solicito", "solicita",
                      "requiero", "requiere", "pido", "falta de",
                      "ayuda para", "comprar", "adquirir", "obtener",
                      "pedir")
    if len(categorias) == 1 \
            and _principal_actual.get("tipo") in (
                "Consulta Medica", "Exámenes Médicos",
                "Insumos Médicos y Quirúrgicos") \
            and "Lentes de Montura" not in _tipos_presentes \
            and _has_any_term(folded, ("lente", "gafas", "anteojos")) \
            and _has_any_term(folded, _verbos_pedido) \
            and not _has_any_term(folded, ("intraocular", "lente ocular",
                                           "lentes de contacto",
                                           "desprendimiento",
                                           "cirugia de catar",
                                           "operacion de catar",
                                           "limpieza")):
        log.warning("%s: secundaria Lentes por pedido explicito omitido", codigo)
        categorias.append({
            "tipo": "Lentes de Montura",
            "especialidad": "Oftalmología"
            if "Oftalmología" in category_registry.get("especialidades", [])
            else _default_especialidad("Lentes de Montura",
                                       category_registry),
            "detalle_exacto": detalle_fallback,
            "es_principal": False})
    # 15-dec auditoría 02:05: medicamentos absorbidos con principal Cirugía/
    # Insumos (el prompt T16 no bastó). Ensanchar la guarda T15 SOLO para
    # Medicamentos: admite Cirugía/Insumos, verbos usar/costear y fármacos
    # nombrados con hasta 2 categorías. Insumos sigue solo-prompt (T14/T16).
    # Lab/context mentions ("insulina basal", "antibiótico para el hogar"
    # already given) are not a medication request: block the fármaco branch.
    _hay_farmaco = _has_any_term(folded, _FARMACO_TERMS) \
        and not _has_any_term(folded, ("insulina basal", "insulina post",
                                       "antibiotico para el hogar",
                                       "dieron de alta con"))
    _menciona_med = _has_any_term(folded, ("medicament", "medicina", "vacuna",
                                           "pastilla", "jarabe", "ampolla"))
    _verbo_med = _has_any_term(folded, _verbos_pedido + ("usar", "costear"))
    # len==2 with literal mention + strong pedido verb (IT-9266689:
    # cirugía + insumos generados y "falta de medicamentos" absorbido).
    _literal_med = _has_any_term(folded, ("medicament", "medicinas"))
    _verbo_fuerte = _has_any_term(
        folded, _verbos_pedido + ("usar", "costear", "urge", "piden"))
    _pasa_med = (
        "Medicamentos" not in _tipos_presentes
        and _principal_actual.get("tipo")
        != "Infraestructura y Servicios Públicos"
        and ((_menciona_med and _verbo_med and len(categorias) == 1
              and _principal_actual.get("tipo") in (
                  "Exámenes Médicos", "Consulta Medica", "Cirugía",
                  "Insumos Médicos y Quirúrgicos"))
             or (_literal_med and _verbo_fuerte and len(categorias) <= 2)
             or (_hay_farmaco and len(categorias) <= 2)))
    if _pasa_med:
        log.warning("%s: secundaria Medicamentos por pedido explicito omitido", codigo)
        _esp_med = (_principal_actual.get("especialidad")
                    if _principal_actual.get("especialidad")
                    in ALLOWED_ESPECIALIDADES_POR_TIPO.get("Medicamentos", [])
                    else _default_especialidad("Medicamentos",
                                                 category_registry))
        categorias.append({
            "tipo": "Medicamentos",
            "especialidad": _esp_med,
            "detalle_exacto": detalle_fallback,
            "es_principal": False})

    # Exactly one principal.
    marcados = [c for c in categorias if c.get("es_principal")]
    if not marcados:
        categorias[0]["es_principal"] = True
    elif len(marcados) > 1:
        for c in categorias:
            c["es_principal"] = c is categorias[0]

    # Urgency rubric: deterministic caps/floors from the Excel feedback.
    tipo_principal = categorias[0]["tipo"]
    detalle_folded = _fold(" ".join(c.get("detalle_exacto", "") for c in categorias))
    # Stem "urgen" covers urgente/urgencia/urgentemente (999-case audit:
    # "urgente" alone missed "con urgencia", e.g. cataracts IT-9710319).
    _urgente_declarada = "urgen" in folded or "emergencia" in folded
    # "bilateral"/"ambos oidos" alone no longer count as severe loss: the
    # audit showed hearing aids bilateral Alta 10/11 vs bilateral cataracts
    # Media — an implicit, non-clinical criterion.
    _perdida_severa = _has_any_term(
        folded, ("perdida auditiva", "perdida del sentido")) \
        or ("50" in folded and "auditiv" in folded)
    if urgencia == "Alta" and "catarat" in folded + " " + detalle_folded \
            and not _urgente_declarada:
        urgencia = "Media"
        log.warning("%s: cataratas Alta -> Media (criterio unificado)", codigo)
    # Reprocesado audit: dental prostheses and lenses are never Alta, even
    # when the requester writes "con urgencia" (the old cap required
    # not _urgente_declarada, so the word alone kept them Alta).
    if urgencia == "Alta" and tipo_principal in (
            "Prótesis Dental", "Lentes de Montura"):
        urgencia = "Media"
        log.warning("%s: prótesis dental/lentes Alta -> Media (no vital)", codigo)
    elif urgencia == "Alta" and tipo_principal == "Prótesis Auditiva" \
            and not _perdida_severa and not _urgente_declarada:
        urgencia = "Media"
        log.warning("%s: prótesis auditiva Alta -> Media (sin riesgo vital)", codigo)
    if urgencia == "Baja" and tipo_principal in (
            "Prótesis Dental", "Prótesis Auditiva", "Lentes de Montura"):
        urgencia = "Media"
        log.warning("%s: prótesis/lentes Baja -> Media (necesidad concreta)", codigo)
    tiene_sede = _has_any_term(folded, _FACILITY_WORDS)
    riesgo_sanitario = _has_any_term(
        folded, ("instalaciones", "pediatria", "emergencia", "sala de parto"))
    if urgencia == "Baja" and tipo_principal == "Infraestructura y Servicios Públicos" \
            and (tiene_sede or riesgo_sanitario):
        urgencia = "Media"
        log.warning("%s: infraestructura en centro de salud Baja -> Media", codigo)
    if (urgencia == "Baja" and _has_any_term(folded, ("mareo", "mareos"))
            and _contains_term(folded, "sed")
            and _has_any_term(folded, ("orinadera", "orina mucho", "poliuria"))):
        urgencia = "Media"
        log.warning("%s: síntomas compatibles con diabetes Baja -> Media", codigo)
    if (urgencia == "Baja" and ("bajando" in folded or "subiendo" in folded)
            and "tension" in folded):
        urgencia = "Media"
        log.warning("%s: tensión inestable sin atención Baja -> Media", codigo)

    # Alta floors: critical infrastructure and clear clinical severity.
    # The same criteria exempt infrastructure from the anti-inflation cap.
    _infra_alta = tipo_principal == "Infraestructura y Servicios Públicos" and (
        _has_any_term(folded, ("colaps", "aguas negras", "vital liquido",
                               "a oscuras", "sin luz", "sin electricidad"))
        or ("suspend" in folded and "atencion" in folded)
        or ("pediatria" in folded and _has_any_term(
            folded, ("aguas", "desbord", "cloaca", "banos", "colaps")))
        or (("sin agua" in folded or "sin el vital" in folded)
            and (tiene_sede or riesgo_sanitario)))
    if _infra_alta and urgencia != "Alta":
        urgencia = "Alta"
        log.warning("%s: infraestructura critica -> Alta", codigo)
    # Reprocesado audit bug: with if/elif, an LLM "Alta" + _infra_alta true
    # fell into the elif and was downgraded to Media. Guard with not _infra_alta.
    elif not _infra_alta and urgencia == "Alta" and tipo_principal == "Infraestructura y Servicios Públicos":
        urgencia = "Media"
        log.warning("%s: infraestructura Alta sin criterio critico -> Media", codigo)
    # "urgente" is a modifier, not a blind floor: non-vital tipos never rise
    # to Alta on the requester's word alone (dental prostheses were Alta).
    if urgencia != "Alta" and _urgente_declarada and tipo_principal not in (
            "Infraestructura y Servicios Públicos", "Lentes de Montura",
            "Prótesis Dental", "Prótesis Auditiva",
            "Equipos y Ayudas Técnicas", "Asistencia Social"):
        urgencia = "Alta"
        log.warning("%s: urgencia declarada en texto -> Alta", codigo)
    if urgencia != "Alta" and tipo_principal == "Cirugía" \
            and _has_any_term(folded, ("inmediata", "inmediato")):
        urgencia = "Alta"
        log.warning("%s: cirugia inmediata declarada -> Alta", codigo)
    if urgencia != "Alta" and tipo_principal == "Cirugía" \
            and _has_any_term(folded, ("nino", "nina", "infantil", "menor")) \
            and _has_any_term(folded, ("inflam", "urgen", "emergencia")):
        urgencia = "Alta"
        log.warning("%s: cirugia pediatrica con inflamacion/urgencia -> Alta", codigo)
    if urgencia != "Alta" and _perdida_severa and tipo_principal in (
            "Cirugía", "Prótesis Auditiva", "Consulta Medica"):
        urgencia = "Alta"
        log.warning("%s: perdida funcional severa -> Alta", codigo)
    if urgencia != "Alta" and "colico" in folded and "nefrit" in folded:
        urgencia = "Alta"
        log.warning("%s: colico nefritico -> Alta", codigo)
    if urgencia != "Alta" and _has_any_term(folded, _ACUTE_CARDIO_TERMS):
        urgencia = "Alta"
        log.warning("%s: sindrome coronario agudo/infarto -> Alta", codigo)
    # Audit 999 floors: active cancer treatment / immediate attention,
    # stroke, and epilepsy left untreated.
    if urgencia != "Alta" and tipo_principal != "Infraestructura y Servicios Públicos" \
            and (_has_any_term(folded, ("radioterap", "quimioterap", "carcinoma"))
                 or ("cancer" in folded and _has_any_term(
                     folded, ("inmediata", "urgen", "emergencia", "biopsia")))):
        urgencia = "Alta"
        log.warning("%s: cancer en tratamiento/atencion inmediata -> Alta", codigo)
    if urgencia != "Alta" and tipo_principal != "Infraestructura y Servicios Públicos" \
            and _has_any_term(folded, ("acv", "cerebrovascular", "ictus",
                                       "hemorragia cerebral",
                                       "accidente cerebrovascular")):
        urgencia = "Alta"
        log.warning("%s: ACV -> Alta", codigo)
    if urgencia != "Alta" and tipo_principal != "Infraestructura y Servicios Públicos" \
            and _has_any_term(folded, ("epilep", "convuls")) \
            and _has_any_term(folded, ("sin tratamiento", "sin tomar",
                                       "sin medicamento", "sin medicinas",
                                       "suspendi", "dejo de tomar",
                                       "semana sin", "sin el medicamento")):
        urgencia = "Alta"
        log.warning("%s: epilepsia/convulsiones sin tratamiento -> Alta", codigo)
    # Written exception: Lentes de Montura never rises to Alta (non-vital),
    # even when the requester says "urgente" (audit consistency rule).
    if urgencia == "Alta" and tipo_principal == "Lentes de Montura":
        urgencia = "Media"
        log.warning("%s: lentes Alta -> Media (excepcion escrita)", codigo)

    _razon_revision = _revision_reason(case_row, folded)
    if _razon_revision is None and categorias[0].get("especialidad") == "No determinada":
        _razon_revision = ("No se pudo determinar la especialidad: "
                           "el texto no justifica ninguna del catálogo")
    requiere = _razon_revision is not None
    motivo = str(item.get("motivo_revision") or "").strip()
    if not requiere and bool(item.get("requiere_revision", False)):
        # The LLM flag stands only when the text lacks specific evidence;
        # with concrete terms the deterministic classification is confident
        # (audit false positives: biopsia prostática, marcapasos claro).
        if not _has_any_term(folded, _SPECIFIC_TERMS):
            requiere = True
        else:
            motivo = ""
    _motivo_generico = _fold(motivo).startswith("informacion insuficiente")
    if requiere and (not motivo or _motivo_generico):
        # A specific deterministic reason always beats the generic default
        # (from the LLM or our own previous fallback): it names the exact
        # missing datum so a reviewer can prioritize.
        motivo = _razon_revision or "Información insuficiente en el texto del caso."

    sugerencias = []
    for s in item.get("sugerencias") or []:
        if isinstance(s, dict) and s.get("tipo_propuesto") and s.get("especialidad_propuesta"):
            sugerencias.append({
                "tipo_propuesto": str(s["tipo_propuesto"]).strip(),
                "especialidad_propuesta": str(s["especialidad_propuesta"]).strip(),
            })

    return {
        "codigo_caso": codigo,
        "urgencia": urgencia,
        "categorias": categorias,
        "sugerencias": sugerencias,
        "requiere_revision": requiere,
        "motivo_revision": motivo if requiere else motivo,
    }


def _get_tokenizer(llm: Any):
    try:
        getter = getattr(llm, "get_tokenizer", None)
        return getter() if callable(getter) else None
    except Exception:
        return None


def _extract_text(result: Any) -> str | None:
    try:
        return result.outputs[0].text
    except Exception:
        return None


def classify_single_with_retry(
    llm: Any,
    case: dict[str, Any],
    category_registry: dict[str, Any],
    sampling_params: Any = None,
    max_retries: int = 2,
) -> dict[str, Any]:
    messages = build_classification_prompt_single(case, category_registry)
    prompt_text = format_chat_prompt(messages, _get_tokenizer(llm))
    codigo = case.get("codigo_caso")
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            outputs = llm.generate([prompt_text], sampling_params)
            text = _extract_text(outputs[0]) if outputs else None
            parsed = parse_single_output(text or "", codigo) if text else None
            if parsed is not None:
                return validate_and_repair_classification(parsed, case, category_registry)
            log.warning("%s: salida vacía/no parseable (intento %d/%d)",
                        codigo, attempt + 1, max_retries + 1)
        except Exception as exc:  # noqa: BLE001 - retry then fallback below
            last_exc = exc
            log.warning("%s: generate falló (intento %d/%d): %s",
                        codigo, attempt + 1, max_retries + 1, exc)
    if last_exc is not None:
        log.error("%s: clasificación falló tras reintentos: %s", codigo, last_exc)
    return validate_and_repair_classification(
        {"codigo_caso": codigo, "urgencia": "Media", "categorias": [], "sugerencias": []},
        case, category_registry)


def classify_cases_bulk(
    llm: Any,
    cases: list[dict[str, Any]],
    category_registry: dict[str, Any],
    sampling_params: Any = None,
) -> list[dict[str, Any]]:
    """Classify one prompt per case in ONE generate call.

    vLLM continuous batching schedules the prompts across GPUs
    (tensor-parallel when configured); cases cannot contaminate
    each other because each prompt contains exactly one case.
    Output order matches input order (vLLM preserves it).
    """
    if not cases:
        return []
    tokenizer = _get_tokenizer(llm)
    prompts = [
        format_chat_prompt(build_classification_prompt_single(c, category_registry), tokenizer)
        for c in cases
    ]
    try:
        outputs = llm.generate(prompts, sampling_params)
    except Exception as exc:
        log.error("Bulk generate falló, degradando a uno en uno: %s", exc)
        return [classify_single_with_retry(llm, c, category_registry, sampling_params)
                for c in cases]
    results: list[dict[str, Any] | None] = [None] * len(cases)
    if outputs is not None and len(outputs) == len(cases):
        for i, (case, out) in enumerate(zip(cases, outputs)):
            text = _extract_text(out)
            parsed = parse_single_output(text or "", case.get("codigo_caso")) if text else None
            if parsed is not None:
                results[i] = validate_and_repair_classification(parsed, case, category_registry)
    for i, case in enumerate(cases):
        if results[i] is None:
            results[i] = classify_single_with_retry(
                llm, case, category_registry, sampling_params, max_retries=1)
    return results  # type: ignore[return-value]


def classify_batch_with_retry(
    llm: Any,
    cases: list[dict[str, Any]],
    category_registry: dict[str, Any],
    sampling_params: Any,
    max_retries: int = 2,
) -> list[dict[str, Any]]:
    """Compatibility shim: old name, new single-case bulk semantics."""
    _ = max_retries
    return classify_cases_bulk(llm, cases, category_registry, sampling_params)


def make_sampling_params(
    category_registry: dict[str, Any] | None = None,
    use_guided: bool = True,
    max_tokens: int = 1024,
):
    """Deterministic SamplingParams, with guided JSON when vLLM supports it."""
    try:
        from vllm import SamplingParams
    except Exception:
        from types import SimpleNamespace
        log.warning("vLLM no disponible: SamplingParams simulado (tests sin GPU)")
        return SimpleNamespace(temperature=0.0, top_p=1.0, max_tokens=max_tokens)
    kwargs: dict[str, Any] = {"temperature": 0.0, "top_p": 1.0, "max_tokens": max_tokens}
    if use_guided and category_registry:
        try:
            from vllm.sampling_params import GuidedDecodingParams
            return SamplingParams(
                guided_decoding=GuidedDecodingParams(
                    json=build_json_schema(category_registry)),
                **kwargs)
        except Exception as exc:
            log.warning("Decodificación guiada no disponible (%s); "
                        "se usa JSON por prompt + validación posterior", exc)
    return SamplingParams(**kwargs)


def merge_case_data(
    case_row: dict[str, Any],
    classification: dict[str, Any],
) -> dict[str, Any]:
    def _fmt_phone(raw: Any):
        if not raw:
            return None
        digits = re.sub(r"\D", "", str(raw))
        if len(digits) == 12 and digits.startswith("58"):
            return f"0{digits[2:5]}-{digits[5:]}"
        return str(raw)

    return {
        "codigo_caso": case_row.get("codigo_caso"),
        "cedula": case_row.get("cedula_raw"),
        "denunciante": case_row.get("denunciante"),
        "telefono": _fmt_phone(case_row.get("telefono_raw")),
        "telefono_alt": _fmt_phone(case_row.get("telefono_alt_raw")),
        "estado": case_row.get("estado"),
        "municipio": case_row.get("municipio"),
        "parroquia": case_row.get("parroquia"),
        "direccion": case_row.get("direccion"),
        "asunto": case_row.get("asunto_limpio"),
        "descripcion": case_row.get("descripcion_limpia"),
        "estatus": case_row.get("estatus"),
        "fecha": case_row.get("fecha"),
        "urgencia": classification.get("urgencia", "Media"),
        "categorias": classification.get("categorias", []),
        "sugerencias": classification.get("sugerencias", []),
        "requiere_revision": bool(classification.get("requiere_revision", False)),
        "motivo_revision": classification.get("motivo_revision", ""),
    }


def _empty_checkpoint() -> dict[str, Any]:
    return {
        "processed_ids": [], "casos": [], "sugerencias_agregadas": [],
        "last_batch": 0, "errors": [],
    }


def _load_checkpoint(checkpoint_path: Path) -> dict[str, Any]:
    if checkpoint_path.exists():
        try:
            with open(checkpoint_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = _empty_checkpoint()
            merged.update(data if isinstance(data, dict) else {})
            return merged
        except Exception as exc:
            log.warning("Checkpoint corrupto (%s); se empieza desde cero", exc)
    return _empty_checkpoint()


def _save_checkpoint(checkpoint_path: Path, state: dict[str, Any]) -> None:
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    with open(checkpoint_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _save_mirror(checkpoint: dict[str, Any], mirror_path: Path | None) -> None:
    if mirror_path is None:
        return
    try:
        mirror_path.parent.mkdir(parents=True, exist_ok=True)
        with open(mirror_path, "w", encoding="utf-8") as f:
            json.dump(checkpoint, f, ensure_ascii=False, indent=2)
        log.info("Checkpoint espejo guardado: %s", mirror_path)
    except Exception as exc:  # never abort classification over the mirror
        log.warning("No se pudo guardar el espejo %s: %s", mirror_path, exc)


def _save_to_drive(checkpoint: dict[str, Any], drive_path: Path) -> None:
    """Backward-compatible alias (Colab Drive path in old notebooks)."""
    _save_mirror(checkpoint, drive_path)


def _resolve_checkpoint_paths(
    checkpoint_path: str | Path | None = None,
    mirror_path: str | Path | None = None,
) -> tuple[Path, Path | None]:
    """Resolve Colab/Kaggle/local checkpoint locations without hardcoding.

    Explicit paths always win. Without them: Drive mirror on Colab,
    /kaggle/working mirror on Kaggle, local-only elsewhere.
    """
    local = Path(checkpoint_path) if checkpoint_path else Path("checkpoint.json")
    if mirror_path:
        return local, Path(mirror_path)
    if checkpoint_path:
        return local, None
    if Path("/content/drive/MyDrive").exists():
        return local, Path("/content/drive/MyDrive/Sys1x10/checkpoint.json")
    if Path("/kaggle/working").exists():
        return local, Path("/kaggle/working/Sys1x10_Output/checkpoint.json")
    return local, None


def classify_all_cases(
    db_path: str,
    llm: Any,
    category_registry: dict[str, Any],
    batch_size: int = 32,
    checkpoint_interval: int = 1,
    checkpoint_path: str | Path | None = None,
    drive_checkpoint_path: str | Path | None = None,
    use_guided: bool = True,
) -> dict[str, Any]:
    """Classify all unprocessed DB cases, one prompt per case.

    ``batch_size`` is now the chunk of individual prompts sent per
    ``generate`` call (checkpoint granularity for the caller), NOT the
    number of cases packed into one prompt. Old callers passing 4 keep
    working correctly, just with smaller chunks.
    """
    sampling_params = make_sampling_params(category_registry, use_guided=use_guided)
    local_path, mirror_path = _resolve_checkpoint_paths(
        checkpoint_path, drive_checkpoint_path)
    chunk_size = max(1, int(batch_size))

    cases = fetch_cases_from_db(db_path)
    log.info("Loaded %d cases for classification", len(cases))

    checkpoint = _load_checkpoint(local_path)
    processed_ids = set(checkpoint.get("processed_ids") or [])
    results = checkpoint.get("casos") or []
    all_suggestions = checkpoint.get("sugerencias_agregadas") or []
    start_batch = int(checkpoint.get("last_batch") or 0)
    errors = checkpoint.get("errors") or []

    remaining_cases = [c for c in cases if c["id"] not in processed_ids]
    log.info("Already processed: %d, Remaining: %d", len(processed_ids), len(remaining_cases))
    if not remaining_cases:
        log.info("All cases already processed!")

    def _persist(last_batch: int) -> None:
        checkpoint.update({
            "processed_ids": list(processed_ids),
            "casos": results,
            "sugerencias_agregadas": all_suggestions,
            "last_batch": last_batch,
            "errors": errors,
        })
        _save_checkpoint(local_path, checkpoint)
        _save_mirror(checkpoint, mirror_path)

    chunks = list(batched(remaining_cases, chunk_size))
    for i, chunk in enumerate(chunks):
        batch_num = start_batch + i + 1
        log.info("Processing chunk %d/%d (%d cases, 1 prompt/case)",
                 batch_num, len(chunks) + start_batch, len(chunk))
        try:
            classifications = classify_cases_bulk(
                llm, chunk, category_registry, sampling_params)
        except Exception as e:
            log.error("Chunk %d failed after retries: %s", batch_num, e)
            errors.append({
                "batch": batch_num, "error": str(e),
                "cases": [c.get("codigo_caso") for c in chunk],
                "timestamp": datetime.now().isoformat(),
            })
            _persist(batch_num)
            continue
        for case_row, classification in zip(chunk, classifications):
            merged = merge_case_data(case_row, classification)
            results.append(merged)
            processed_ids.add(case_row["id"])
            all_suggestions.extend(classification.get("sugerencias", []))
        if checkpoint_interval and batch_num % checkpoint_interval == 0:
            _persist(batch_num)
            log.info("Checkpoint saved at chunk %d (local=%s mirror=%s)",
                     batch_num, local_path, mirror_path)

    _persist(start_batch + len(chunks))
    return {
        "timestamp": datetime.now().isoformat(),
        "total_casos": len(results),
        "casos": results,
        "sugerencias_agregadas": all_suggestions,
        "errors": errors,
    }


def update_category_registry(
    registry: dict[str, Any],
    suggestions: list[dict[str, Any]],
) -> dict[str, Any]:
    pending = registry.get("pending_review", [])
    for suggestion in suggestions:
        tipo = (suggestion.get("tipo_propuesto") or "").strip()
        especialidad = (suggestion.get("especialidad_propuesta") or "").strip()
        if not tipo or not especialidad:
            continue
        existing = next(
            (p for p in pending
             if p.get("tipo_propuesto") == tipo
             and p.get("especialidad_propuesta") == especialidad),
            None)
        if existing:
            existing["veces_propuesto"] = existing.get("veces_propuesto", 0) + 1
        else:
            pending.append({
                "tipo_propuesto": tipo,
                "especialidad_propuesta": especialidad,
                "veces_propuesto": 1,
                "aprobado": False,
            })
    registry["pending_review"] = pending
    registry["version"] = registry.get("version", 1) + 1
    return registry
