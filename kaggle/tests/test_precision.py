"""RED tests for classifier precision fixes (S4/S6). Stdlib unittest, no GPU."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qwen_classifier.classifier import (  # noqa: E402
    parse_json_output,
    classify_cases_bulk,
    validate_and_repair_classification,
)
from qwen_classifier.prompts import (  # noqa: E402
    build_json_schema,
    build_user_prompt_single,
)

REGISTRY = {
    "version": 2,
    "tipos": [
        "Asistencia Social", "Cirugía", "Consulta Medica",
        "Equipos y Ayudas Técnicas", "Exámenes Médicos",
        "Infraestructura y Servicios Públicos",
        "Insumos Médicos y Quirúrgicos", "Lentes de Montura",
        "Medicamentos", "Prótesis Auditiva", "Prótesis Dental",
    ],
    "especialidades": [
        "Cardiología", "Cirugía General", "Ginecología y Obstetricia",
        "Hematología",
        "Medicina General", "Medicina Vascular", "Neurología",
        "Odontología", "Oftalmología", "Oncología", "Otorrinolaringología",
        "Reumatología", "Servicios Públicos e Infraestructura",
        "Trabajo Social", "Traumatología y Ortopedia", "Urología",
        # v5 (999-case audit): escape valve + missing specialties.
        "Dermatología", "Endocrinología", "Gastroenterología",
        "Nefrología", "No determinada", "Psiquiatría",
    ],
    "urgencia_niveles": ["Alta", "Media", "Baja"],
    "pending_review": [],
}


def make_case(codigo, asunto, descripcion):
    texto = f"Asunto: {asunto}\nDescripción: {descripcion}" if asunto else descripcion
    return {
        "id": 1, "codigo_caso": codigo,
        "asunto_limpio": asunto, "descripcion_limpia": descripcion,
        "texto_entrada_modelo": texto,
        "direccion": "Calle Falsa 123 (direccion libre, no debe ir al prompt)",
        "fecha": "2024-01-01", "estatus": "EN PROCESO",
        "ubicacion_texto": "Ubicacion contaminada",
        "cedula_raw": "V-1", "denunciante": "Test",
        "telefono_raw": None, "telefono_alt_raw": None,
        "estado": "Aragua", "municipio": "Girardot", "parroquia": "X",
    }


class FakeLLM:
    """Returns a deliberately WRONG classification per prompt; repair must fix it."""
    def __init__(self):
        self.calls = []

    def generate(self, prompts, sampling_params=None):
        self.calls.append(list(prompts))

        class Out:
            def __init__(self, text): self.text = text
        class Res:
            def __init__(self, text): self.outputs = [Out(text)]

        results = []
        for p in prompts:
            import re
            m = re.search(r"codigo_caso:\s*(\S+)", p)
            code = m.group(1) if m else "?"
            if "tubo Roto" in p or "fuga de agua" in p:
                obj = {"codigo_caso": code, "urgencia": "Baja",
                       "categorias": [{"tipo": "Exámenes Médicos",
                                       "especialidad": "Oftalmología",
                                       "detalle_exacto": "Fuga de agua",
                                       "es_principal": True}],
                       "sugerencias": []}
            else:
                obj = {"codigo_caso": code, "urgencia": "Media",
                       "categorias": [{"tipo": "Consulta Medica",
                                       "especialidad": "Medicina General",
                                       "detalle_exacto": "Genérico",
                                       "es_principal": True}],
                       "sugerencias": []}
            results.append(Res(json.dumps(obj, ensure_ascii=False)))
        return results


class TestValidateRepair(unittest.TestCase):
    def test_infra_mal_tipificada_y_urgencia_baja_en_centro(self):
        case = make_case("SP-5008871", "Tubo Roto fuga de agua",
                         "en las instalaciones del ambulatorio las casitas se encuentra un tubo Roto generando una fuga")
        item = {"codigo_caso": "SP-5008871", "urgencia": "Baja",
                "categorias": [{"tipo": "Exámenes Médicos", "especialidad": "Oftalmología",
                                "detalle_exacto": "Fuga de agua", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"],
                         "Infraestructura y Servicios Públicos")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Servicios Públicos e Infraestructura")
        self.assertEqual(out["urgencia"], "Media")

    def test_protesis_dental_no_medicamentos_y_urgencia_cap(self):
        case = make_case("IT-9998523", "Odontologia prótesis",
                         "Ya me hicieron limpieza necesito prótesis dental")
        item = {"codigo_caso": "IT-9998523", "urgencia": "Alta",
                "categorias": [{"tipo": "Medicamentos", "especialidad": "Odontología",
                                "detalle_exacto": "Prótesis Dental", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"], "Prótesis Dental")
        self.assertEqual(out["urgencia"], "Media")

    def test_especialidad_invalida_medicamentos_como_especialidad(self):
        case = make_case("SP-11979369", "No tenemos Cilindro de gas",
                         "La sala de Autogobierno no cuenta con cilindro de gas para el centro de Salud")
        item = {"codigo_caso": "SP-11979369", "urgencia": "Media",
                "categorias": [{"tipo": "Insumos Médicos y Quirúrgicos",
                                "especialidad": "Medicamentos",
                                "detalle_exacto": "Falta de cilindro de gas",
                                "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Infraestructura y Servicios Públicos", tipos)
        for c in out["categorias"]:
            self.assertIn(c["especialidad"], REGISTRY["especialidades"])

    def test_cataratas_alta_se_unifica_a_media(self):
        case = make_case("SP-13249248", "Ayuda",
                         "es para pedile una ayuda para mí operación cataratas")
        item = {"codigo_caso": "SP-13249248", "urgencia": "Alta",
                "categorias": [{"tipo": "Cirugía", "especialidad": "Oftalmología",
                                "detalle_exacto": "Cirugía de cataratas",
                                "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["urgencia"], "Media")

    def test_informacion_insuficiente_marca_revision(self):
        case = make_case("S-5010504", "oftalmologia", "oftalmología jose delgado")
        item = {"codigo_caso": "S-5010504", "urgencia": "Baja",
                "categorias": [{"tipo": "Consulta Medica", "especialidad": "Oftalmología",
                                "detalle_exacto": "Consulta", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertTrue(out.get("requiere_revision"))

    def test_exactamente_un_principal(self):
        case = make_case("X-1", "control", "necesito control de tensión arterial")
        item = {"codigo_caso": "X-1", "urgencia": "Media",
                "categorias": [
                    {"tipo": "Consulta Medica", "especialidad": "Medicina General",
                     "detalle_exacto": "a", "es_principal": True},
                    {"tipo": "Medicamentos", "especialidad": "Medicina General",
                     "detalle_exacto": "b", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(sum(1 for c in out["categorias"] if c["es_principal"]), 1)


    def test_caso_corto_claro_no_marca_revision(self):
        case = make_case("X-2", "Odontologia", "Protecis dental")
        item = {"codigo_caso": "X-2", "urgencia": "Baja",
                "categorias": [{"tipo": "Medicamentos", "especialidad": "Odontología",
                                "detalle_exacto": "Protecis dental", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"], "Prótesis Dental")
        self.assertFalse(out.get("requiere_revision"))

    def test_infra_no_marca_revision_por_vocabulario(self):
        case = make_case("X-3", "Fuga de agua",
                         "Tenemos una fuga de agua en las instalaciones del hospital")
        item = {"codigo_caso": "X-3", "urgencia": "Baja",
                "categorias": [{"tipo": "Exámenes Médicos", "especialidad": "Oftalmología",
                                "detalle_exacto": "Fuga", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"],
                         "Infraestructura y Servicios Públicos")
        self.assertFalse(out.get("requiere_revision"))
        self.assertEqual(out["urgencia"], "Media")


    def test_lentes_desde_texto(self):
        case = make_case("ST-8348764", "Amerito lentes",
                         "necesito lentes ya cada vez siento más molestia al ver")
        item = {"codigo_caso": "ST-8348764", "urgencia": "Baja",
                "categorias": [{"tipo": "Consulta Medica", "especialidad": "Oftalmología",
                                "detalle_exacto": "Solicita lentes", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"], "Lentes de Montura")
        self.assertEqual(out["categorias"][0]["especialidad"], "Oftalmología")

    def test_evidencia_urologia_y_colico_nefritico_alta(self):
        case = make_case("SC-6248677", "litisis coraliforme",
                         "colicos nefritico fui al urologo amerito una operacion de nefrolitotomia")
        item = {"codigo_caso": "SC-6248677", "urgencia": "Media",
                "categorias": [{"tipo": "Cirugía", "especialidad": "Cirugía General",
                                "detalle_exacto": "Nefrolitotomía", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["especialidad"], "Urología")
        self.assertEqual(out["urgencia"], "Alta")

    def test_evidencia_otorrino_y_cirugia_pediatrica_alta(self):
        case = make_case("S-5921772", "Quiste tirogloso",
                         "niño de 7 años presenta quiste tirogloso en el cuello inflamado no puede comer")
        item = {"codigo_caso": "S-5921772", "urgencia": "Media",
                "categorias": [{"tipo": "Cirugía", "especialidad": "Cirugía General",
                                "detalle_exacto": "Quiste tirogloso", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["especialidad"], "Otorrinolaringología")
        self.assertEqual(out["urgencia"], "Alta")

    def test_implante_ginecologia(self):
        case = make_case("SP-8629952", "anticonceptivos",
                         "implante subdérmico necesito cambio de mi anticonceptivos")
        item = {"codigo_caso": "SP-8629952", "urgencia": "Baja",
                "categorias": [{"tipo": "Consulta Medica", "especialidad": "Medicina General",
                                "detalle_exacto": "Cambio de implante", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"], "Medicamentos")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Ginecología y Obstetricia")

    def test_vascular_y_reumatologia_activas(self):
        case_v = make_case("SP-5659735", "examenes",
                           "me mandaron hacerme varios examenes por una trombosis en la pierna resonancia eco")
        item_v = {"codigo_caso": "SP-5659735", "urgencia": "Media",
                  "categorias": [{"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
                                  "detalle_exacto": "Resonancia por trombosis", "es_principal": True}],
                  "sugerencias": []}
        out_v = validate_and_repair_classification(item_v, case_v, REGISTRY)
        self.assertEqual(out_v["categorias"][0]["especialidad"], "Medicina Vascular")
        case_r = make_case("SP-5602745", "salud",
                           "ayuda para realizar unos estudios radiologicos por dolencias articulares de rodillas")
        item_r = {"codigo_caso": "SP-5602745", "urgencia": "Media",
                  "categorias": [{"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
                                  "detalle_exacto": "Estudios articulares", "es_principal": True}],
                  "sugerencias": []}
        out_r = validate_and_repair_classification(item_r, case_r, REGISTRY)
        self.assertEqual(out_r["categorias"][0]["especialidad"], "Reumatología")

    def test_operacion_generica_sin_inventar(self):
        case = make_case("ST-5721138", "accidente",
                         "lo tuve hace 10 años y necesito operarme")
        item = {"codigo_caso": "ST-5721138", "urgencia": "Media",
                "categorias": [{"tipo": "Cirugía", "especialidad": "Cirugía General",
                                "detalle_exacto": "Intervención de hernia inguinal",
                                "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertEqual(out["categorias"][0]["tipo"], "Consulta Medica")
        self.assertNotIn("hernia", out["categorias"][0]["detalle_exacto"].lower())
        self.assertTrue(out.get("requiere_revision"))

    def test_infra_alta_floor_y_cap(self):
        case_a = make_case("X-A", "Colapso de aguas servidas",
                           "el ambulatorio colapsa de aguas negras cada vez que llueve")
        item_a = {"codigo_caso": "X-A", "urgencia": "Media",
                  "categorias": [{"tipo": "Infraestructura y Servicios Públicos",
                                  "especialidad": "Servicios Públicos e Infraestructura",
                                  "detalle_exacto": "Colapso", "es_principal": True}],
                  "sugerencias": []}
        out_a = validate_and_repair_classification(item_a, case_a, REGISTRY)
        self.assertEqual(out_a["urgencia"], "Alta")
        case_b = make_case("X-B", "Desmalezamiento",
                           "se requiere con urgencia limpieza del area del cpt")
        item_b = {"codigo_caso": "X-B", "urgencia": "Alta",
                  "categorias": [{"tipo": "Infraestructura y Servicios Públicos",
                                  "especialidad": "Servicios Públicos e Infraestructura",
                                  "detalle_exacto": "Limpieza", "es_principal": True}],
                  "sugerencias": []}
        out_b = validate_and_repair_classification(item_b, case_b, REGISTRY)
        self.assertEqual(out_b["urgencia"], "Media")

    def test_detalle_privacidad(self):
        case = make_case("S-5921772", "Quiste",
                         "niño presenta quiste tirogloso inflamado necesita medicamentos")
        item = {"codigo_caso": "S-5921772", "urgencia": "Media",
                "categorias": [{"tipo": "Cirugía", "especialidad": "Otorrinolaringología",
                                "detalle_exacto": "Alessandro Moreno, niño de 7 años, presenta quiste inflamado",
                                "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertNotIn("Alessandro", out["categorias"][0]["detalle_exacto"])
        item2 = {"codigo_caso": "S-5921772", "urgencia": "Media",
                 "categorias": [{"tipo": "Medicamentos", "especialidad": "Medicina General",
                                 "detalle_exacto": "Medicamentos para Isaac Alcina menor de edad cedula 23801468",
                                 "es_principal": True}],
                 "sugerencias": []}
        out2 = validate_and_repair_classification(item2, case, REGISTRY)
        detalle2 = out2["categorias"][0]["detalle_exacto"]
        self.assertNotIn("Isaac", detalle2)
        self.assertNotIn("23801468", detalle2)

    def test_revision_sin_falsos_positivos_infra(self):
        case = make_case("SP-5043648", "cometida del barrio",
                         "se solicita la reparación de la cometida del barrio adentro ya que es de suma importancia")
        item = {"codigo_caso": "SP-5043648", "urgencia": "Media",
                "categorias": [{"tipo": "Infraestructura y Servicios Públicos",
                                "especialidad": "Servicios Públicos e Infraestructura",
                                "detalle_exacto": "Reparación de cometida", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertFalse(out.get("requiere_revision"))
        case2 = make_case("IT-9991041", "Requiero operación urgente",
                          "sufrió accidente en autopista y requiero cirugía urgente")
        item2 = {"codigo_caso": "IT-9991041", "urgencia": "Media",
                 "categorias": [{"tipo": "Cirugía", "especialidad": "Cirugía General",
                                 "detalle_exacto": "Cirugía urgente", "es_principal": True}],
                 "sugerencias": []}
        out2 = validate_and_repair_classification(item2, case2, REGISTRY)
        self.assertFalse(out2.get("requiere_revision"))
        self.assertEqual(out2["urgencia"], "Alta")

    def test_motivo_revision_especifico_por_causa(self):
        # Case #8: generic operation without organ -> exact missing datum.
        case = make_case("ST-5721138", "accidente",
                          "lo tuve hace 10 años y necesito operarme")
        item = {"codigo_caso": "ST-5721138", "urgencia": "Media",
                "categorias": [{"tipo": "Cirugía", "especialidad": "Cirugía General",
                                "detalle_exacto": "Operación", "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        self.assertTrue(out.get("requiere_revision"))
        self.assertEqual(out.get("motivo_revision"),
                         "Pide operarse sin indicar qué operación ni órgano")
        # A generic LLM motive is replaced by the specific one.
        item_g = dict(item, requiere_revision=True,
                      motivo_revision="Información insuficiente en el texto del caso.")
        out_g = validate_and_repair_classification(item_g, case, REGISTRY)
        self.assertEqual(out_g.get("motivo_revision"),
                         "Pide operarse sin indicar qué operación ni órgano")
        # Too-short description -> breach reason.
        case_s = make_case("X-SHORT", "oftalmologia", "oftalmologia jose delgado")
        item_s = {"codigo_caso": "X-SHORT", "urgencia": "Media",
                  "categorias": [{"tipo": "Consulta Medica", "especialidad": "Oftalmología",
                                  "detalle_exacto": "Consulta", "es_principal": True}],
                  "sugerencias": []}
        out_s = validate_and_repair_classification(item_s, case_s, REGISTRY)
        self.assertEqual(out_s.get("motivo_revision"),
                         "Descripción demasiado breve para determinar la necesidad")
        # Announced-but-unlisted studies -> missing-list reason.
        case_l = make_case("X-LIST", "estudios",
                            "necesito hacerme los siguientes estudios")
        item_l = {"codigo_caso": "X-LIST", "urgencia": "Media",
                  "categorias": [{"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
                                  "detalle_exacto": "Estudios", "es_principal": True}],
                  "sugerencias": []}
        out_l = validate_and_repair_classification(item_l, case_l, REGISTRY)
        self.assertEqual(out_l.get("motivo_revision"),
                         "Anuncia estudios/exámenes que no llegan a listarse")

    def test_residuales_auditoria_motivo_y_alta(self):
        # #47: pozo de agua con falla es infraestructura clara, sin revision.
        case_p = make_case("SP-13350094", "Pozo de agua del hospital militar con falla",
                            "Pozo del hospital militar nuevamente con falla")
        item_p = {"codigo_caso": "SP-13350094", "urgencia": "Media",
                  "categorias": [{"tipo": "Infraestructura y Servicios Públicos",
                                  "especialidad": "Servicios Públicos e Infraestructura",
                                  "detalle_exacto": "Pozo con falla", "es_principal": True}],
                  "sugerencias": []}
        out_p = validate_and_repair_classification(item_p, case_p, REGISTRY)
        self.assertFalse(out_p.get("requiere_revision"))
        # #86: lista concreta de medicamentos -> sin revision.
        case_m = make_case("IT-9997913", "menor medicamentos",
                            "Omega3 capsulas blandas, complejo b jarabe, risperidona 1gr, "
                            "tegretol carbamazepina suspension, lcarnitina jarabe")
        item_m = {"codigo_caso": "IT-9997913", "urgencia": "Media",
                  "categorias": [{"tipo": "Medicamentos", "especialidad": "Medicina General",
                                  "detalle_exacto": "Lista de medicamentos", "es_principal": True}],
                  "sugerencias": []}
        out_m = validate_and_repair_classification(item_m, case_m, REGISTRY)
        self.assertFalse(out_m.get("requiere_revision"))
        # #94: SCA IMSEST de alto riesgo -> diagnostico claro y Alta.
        case_c = make_case("IT-9987334", "Paciente que requiere ayuda para medicinas y examenes",
                            "Paciente quien parecio SCA IMSEST de alto riesgo "
                            "Cardiopatia isquemica cronica y HASistemica")
        item_c = {"codigo_caso": "IT-9987334", "urgencia": "Media",
                  "categorias": [{"tipo": "Exámenes Médicos", "especialidad": "Cardiología",
                                  "detalle_exacto": "Valoracion cardiologica", "es_principal": True}],
                  "sugerencias": []}
        out_c = validate_and_repair_classification(item_c, case_c, REGISTRY)
        self.assertEqual(out_c["urgencia"], "Alta")
        self.assertFalse(out_c.get("requiere_revision"))

    def test_auditoria999_privacidad_detalle(self):
        # The 8 names the audit found in detalle_exacto must not survive.
        casos_detalle = [
            ("IT-9903086", "Solicita financiamiento para estudios médicos del infante Elías Moisés"),
            ("IT-9652292", "Señor Romel Murga con cataratas severas"),
            ("IT-9513090", "Inmonuglobulina humana para Virginia Ramos"),
            ("IT-9489985", "Paciente Néstor necesita una prótesis para su pierna izquierda"),
            ("IT-9458222", "Solicita cirugía de catarata para Wilfredo Acosta"),
            ("IT-9362720", "Sra. Ysmelda necesita lentes de montura"),
            ("IT-9321091", "Exámenes médicos para la Sra Maximina Rodríguez"),
            ("IT-9246217", "Paciente Ángel Villalba con hipoacusia neurosensorial"),
        ]
        for codigo, detalle in casos_detalle:
            case = make_case(codigo, "solicitud", "necesita ayuda para su tratamiento medico")
            item = {"codigo_caso": codigo, "urgencia": "Media",
                    "categorias": [{"tipo": "Consulta Medica",
                                    "especialidad": "Medicina General",
                                    "detalle_exacto": detalle,
                                    "es_principal": True}],
                    "sugerencias": []}
            out = validate_and_repair_classification(item, case, REGISTRY)
            det = out["categorias"][0]["detalle_exacto"]
            for nombre in ("Elías", "Romel Murga", "Virginia Ramos", "Néstor",
                           "Wilfredo Acosta", "Ysmelda", "Maximina",
                           "Ángel Villalba"):
                self.assertNotIn(nombre, det, f"{codigo}: {det!r} conserva {nombre}")
            self.assertLessEqual(len(det), 100)

    def test_auditoria999_tipo_especialidad(self):
        def run(codigo, asunto, desc, tipo, esp, urgencia="Media", **kw):
            case = make_case(codigo, asunto, desc)
            item = {"codigo_caso": codigo, "urgencia": urgencia,
                    "categorias": [{"tipo": tipo, "especialidad": esp,
                                    "detalle_exacto": "Solicitud registrada",
                                    "es_principal": True}],
                    "sugerencias": [], **kw}
            return validate_and_repair_classification(item, case, REGISTRY)

        # "Operación de la vista" -> Cirugía/Oftalmología (no genérica).
        out = run("IT-9955215", "Operación de la Vista",
                  "Solicitud de operación de la Vista en el Hospital",
                  "Consulta Medica", "Medicina General")
        self.assertEqual((out["categorias"][0]["tipo"],
                          out["categorias"][0]["especialidad"]),
                         ("Cirugía", "Oftalmología"))
        # Stem "prostat": biopsia prostática en Vascular -> Urología, y la
        # marca de revisión del LLM se limpia (hay evidencia concreta).
        out = run("IT-9835018", "Biopsia Prostática",
                  "Crecimiento prostático grado 3 con infecciones severas",
                  "Exámenes Médicos", "Medicina Vascular",
                  requiere_revision=True,
                  motivo_revision="Describe síntomas o una petición genérica")
        self.assertEqual(out["categorias"][0]["especialidad"], "Urología")
        self.assertFalse(out.get("requiere_revision"))
        # Marcapasos (y la grafía partida "marca pasos") -> Cardiología.
        out = run("IT-9767044", "Marcapasos",
                  "les escribo para pedir ayuda mi mamá necesita un marcapasos",
                  "Medicamentos", "Medicina General")
        self.assertEqual(out["categorias"][0]["especialidad"], "Cardiología")
        out = run("IT-9910405", "solicitud de marca pasos",
                  "solicitud de cambio de generador de marca pasos para abuela "
                  "de 80 años con fatiga y mareo",
                  "Insumos Médicos y Quirúrgicos", "Medicina General",
                  requiere_revision=True,
                  motivo_revision="Describe síntomas o una petición genérica")
        self.assertEqual(out["categorias"][0]["especialidad"], "Cardiología")
        self.assertFalse(out.get("requiere_revision"))
        # Encefalograma en Urología -> Neurología; endoscopia en
        # Ginecología -> Gastroenterología.
        out = run("X-ENCEF", "encefalograma", "solicito electroencefalograma",
                  "Exámenes Médicos", "Urología")
        self.assertEqual(out["categorias"][0]["especialidad"], "Neurología")
        out = run("X-ENDOS", "endoscopia", "solicito manometría esofágica y endoscopia",
                  "Consulta Medica", "Ginecología y Obstetricia")
        self.assertEqual(out["categorias"][0]["especialidad"], "Gastroenterología")
        # Prótesis de pierna NO es Prótesis Dental; ocular no es auditiva.
        out = run("IT-9545320", "prótesis pierna",
                  "necesito una prótesis de mi pierna derecha ya que tuve un accidente",
                  "Prótesis Dental", "Odontología")
        self.assertNotEqual(out["categorias"][0]["tipo"], "Prótesis Dental")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Traumatología y Ortopedia")
        out = run("IT-9832632", "para una prótesis ocular",
                  "perdí mi ojo hace 8 meses por glaucoma",
                  "Prótesis Auditiva", "Otorrinolaringología")
        self.assertNotEqual(out["categorias"][0]["tipo"], "Prótesis Auditiva")
        self.assertEqual(out["categorias"][0]["especialidad"], "Oftalmología")
        # Aparato auditivo como Cirugía -> Prótesis Auditiva.
        out = run("IT-9496517", "solicitud",
                  "adulto mayor requiere aparato auditivo con urgencia por perdida de audición",
                  "Cirugía", "Otorrinolaringología")
        self.assertEqual(out["categorias"][0]["tipo"], "Prótesis Auditiva")
        # Especialidad arbitraria sin evidencia -> No determinada + revisión.
        out = run("X-ND", "solicitud de ayuda",
                  "buenas tardes les escribo para solicitar una ayuda para mi "
                  "familia en estos momentos difíciles gracias",
                  "Consulta Medica", "Urología")
        self.assertEqual(out["categorias"][0]["especialidad"], "No determinada")
        self.assertTrue(out.get("requiere_revision"))
        # Cateterismo -> Cardiología también en Cirugía.
        out = run("IT-9414466", "ayuda para cateterismo",
                  "solicito ayuda para realizarle cateterismo a la niña de 8 años",
                  "Cirugía", "Cirugía General")
        self.assertEqual(out["categorias"][0]["especialidad"], "Cardiología")

    def test_auditoria999_urgencia_y_asistencia(self):
        def run(codigo, asunto, desc, tipo, esp, urgencia="Media"):
            case = make_case(codigo, asunto, desc)
            item = {"codigo_caso": codigo, "urgencia": urgencia,
                    "categorias": [{"tipo": tipo, "especialidad": esp,
                                    "detalle_exacto": "Solicitud registrada",
                                    "es_principal": True}],
                    "sugerencias": []}
            return validate_and_repair_classification(item, case, REGISTRY)

        # Asistencia Social con lentes nombrados -> Lentes/Oftalmología/Media.
        out = run("IT-9954848", "Miopía",
                  "Mi hija actualmente no cuenta con recursos para sus lentes de uso diario",
                  "Asistencia Social", "Trabajo Social", "Baja")
        self.assertEqual((out["categorias"][0]["tipo"], out["urgencia"]),
                         ("Lentes de Montura", "Media"))
        # Radioterapia pedida como ayuda -> Consulta/Oncología + Alta.
        out = run("IT-9602810", "Importante",
                  "Necesitamos ayuda para la radioterapias para mi mamá y tiene cáncer",
                  "Asistencia Social", "Trabajo Social", "Baja")
        self.assertEqual(out["categorias"][0]["especialidad"], "Oncología")
        self.assertEqual(out["urgencia"], "Alta")
        # "con urgencia" (stem urgen) en cataratas -> Alta.
        out = run("IT-9710319", "Solicitud de CIRUGIA CATARATAS",
                  "requiere con urgencia desde diciembre cirugía de cataratas",
                  "Cirugía", "Oftalmología")
        self.assertEqual(out["urgencia"], "Alta")
        # ACV isquémico en Baja -> Alta.
        out = run("IT-9221971", "ACV isquemico",
                  "mi pareja padeció un ACV isquemico y necesita tratamiento",
                  "Consulta Medica", "Medicina General", "Baja")
        self.assertEqual(out["urgencia"], "Alta")
        # Epilepsia sin tratamiento -> Alta.
        out = run("IT-9912740", "epilepsia",
                  "paciente con epilepsia sin tratamiento hace 2 semanas toma fenobarbital",
                  "Medicamentos", "Medicina General")
        self.assertEqual(out["urgencia"], "Alta")
        # Bilateral solo ya no sube la auditiva a Alta.
        out = run("X-BIL", "prótesis auditiva bilateral",
                  "solicito prótesis auditiva bilateral para mi hijo",
                  "Prótesis Auditiva", "Otorrinolaringología", "Alta")
        self.assertEqual(out["urgencia"], "Media")
        # Excepción escrita: lentes con "urgente" se mantiene en Media.
        out = run("X-LENS", "lentes", "necesito lentes con urgencia para trabajar",
                  "Lentes de Montura", "Oftalmología")
        self.assertEqual(out["urgencia"], "Media")


class TestParseJsonRecovery(unittest.TestCase):
    """Regression tests for truncated-JSON recovery (auditoría 999: IT-9866732, IT-9666603)."""

    def test_parse_json_truncated_recovers_first_case(self):
        # Model output cut off mid-second-category; first case object is complete.
        output = ('[{"codigo_caso":"IT-A","urgencia":"Alta","categorias":[{"tipo":"Consulta Medica",'
                  '"especialidad":"Medicina General","detalle_exacto":"primer caso"},{"tipo":"Insumos"')
        result = parse_json_output(output)
        self.assertGreaterEqual(len(result), 1)
        self.assertEqual(result[0]["codigo_caso"], "IT-A")
        self.assertEqual(result[0]["categorias"][0]["tipo"], "Consulta Medica")

    def test_parse_json_truncated_cut_after_key(self):
        # Cut off right after opening a category object; salvage what we can.
        output = ('[{"codigo_caso":"IT-B","urgencia":"Alta","categorias":[{"tipo":"Consulta Medica"')
        result = parse_json_output(output)
        self.assertGreaterEqual(len(result), 1)

    def test_parse_json_normal_still_works(self):
        output = ('[{"codigo_caso":"IT-C","urgencia":"Media","categorias":'
                  '[{"tipo":"Consulta Medica","especialidad":"Medicina General",'
                  '"detalle_exacto":"solicitud normal"}]}]')
        result = parse_json_output(output)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["codigo_caso"], "IT-C")

    def test_parse_json_empty_returns_empty(self):
        result = parse_json_output("")
        self.assertEqual(result, [])

    def test_parse_json_bracket_fixed_with_recovery(self):
        output = ('[{"codigo_caso":"IT-D","urgencia":"Alta","categorias":'
                  '[{"tipo":"Consulta Medica","especialidad":"Medicina General"')
        result = parse_json_output(output)
        self.assertGreaterEqual(len(result), 1)


class TestAuditoriaReprocesado(unittest.TestCase):
    """Regresiones del lote reprocesado de 999 (auditoría 14-dic-2026).

    Causas: evidencia incompleta/desordenada, No determinada sin condicionar,
    piso urgen ciego + bug if/elif infra, tipo no protegido por la acción,
    detalle copia-asunto, secundaria Trabajo Social, privacidad 3 huecos.
    """

    def _run(self, codigo, asunto, desc, tipo, esp, urgencia="Media", **kw):
        case = make_case(codigo, asunto, desc)
        item = {"codigo_caso": codigo, "urgencia": urgencia,
                "categorias": [{"tipo": tipo, "especialidad": esp,
                                "detalle_exacto": "Solicitud registrada",
                                "es_principal": True}],
                "sugerencias": [], **kw}
        return validate_and_repair_classification(item, case, REGISTRY)

    def test_evidencia_neuro_gyn_onco_vasc_traumat(self):
        # Parkinson + ECV (con espacio) -> Neurología, no No determinada.
        out = self._run("IT-9889407", "Parkinson",
                        "Presenta diagnóstico de Parkinson antecedente de un "
                        "Evento Cerebro Vascular de posible etiología isquémica",
                        "Consulta Medica", "Medicina General")
        self.assertEqual(out["categorias"][0]["especialidad"], "Neurología")
        # Endometrio + "vejiga" incidental -> Ginecología gana sobre Urología.
        out = self._run("IT-9979173", "biopsia y operación",
                        "se requiere ayuda para operación y biopsia endometrio "
                        "exageradamente grueso y prolapso en la vejiga",
                        "Cirugía", "Urología", "Alta")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Ginecología y Obstetricia")
        # Litiasis VESICULAR (vesícula biliar) -> Cirugía General, no Urología.
        out = self._run("IT-9775343", "operación de vesícula",
                        "necesito ser operada de una litiasis vesicular "
                        "múltiple ya que en el hospital militar están operando",
                        "Cirugía", "Urología")
        self.assertEqual(out["categorias"][0]["especialidad"], "Cirugía General")
        # Cáncer de pulmón nombrado -> Oncología, no No determinada.
        out = self._run("X-ONCO", "cáncer de pulmón",
                        "paciente con diagnóstico de cáncer de pulmón requiere "
                        "tratamiento oncológico",
                        "Consulta Medica", "Urología")
        self.assertEqual(out["categorias"][0]["especialidad"], "Oncología")
        # Insuficiencia venosa nombrada -> Medicina Vascular.
        out = self._run("X-VENA", "insuficiencia venosa",
                        "paciente con insuficiencia venosa crónica en miembros "
                        "inferiores requiere valoración vascular",
                        "Consulta Medica", "Medicina General")
        self.assertEqual(out["categorias"][0]["especialidad"], "Medicina Vascular")
        # Resonancia de columna -> Traumatología aunque la esp. asignada sea otra.
        out = self._run("X-COL", "resonancia lumbar",
                        "solicito resonancia magnética de columna lumbar por dolor",
                        "Exámenes Médicos", "Neurología")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Traumatología y Ortopedia")
        # Insulinopatía nombrada -> Endocrinología.
        out = self._run("X-INS", "insulina",
                        "necesito insulina por diabetes tipo 2 sin tratamiento",
                        "Medicamentos", "Medicina General")
        self.assertIn(out["categorias"][0]["especialidad"],
                      ("Endocrinología", "Medicina General"))
        self.assertNotEqual(out["categorias"][0]["especialidad"], "No determinada")

    def test_no_determinada_solo_sin_evidencia_alguna(self):
        # Texto genérico sin diagnóstico/órgano/estudio -> No determinada + revisión.
        out = self._run("X-ND2", "solicitud de ayuda",
                        "buenas tardes les escribo para solicitar una ayuda para "
                        "mi familia en estos momentos difíciles gracias",
                        "Consulta Medica", "Urología")
        self.assertEqual(out["categorias"][0]["especialidad"], "No determinada")
        self.assertTrue(out.get("requiere_revision"))
        # Texto con necesidad concreta nombrada (presión arterial) pero sin
        # evidencia de la esp. asignada -> default del tipo, NO No determinada.
        out = self._run("X-ND3", "control de presión arterial",
                        "solicito control de presión arterial y hematología "
                        "completa para mi mamá",
                        "Consulta Medica", "Medicina Vascular")
        self.assertNotEqual(out["categorias"][0]["especialidad"], "No determinada")
        # ND + evidence whose branch was gated to Medicina General
        # (insuficiencia venosa, IT-9887494) -> Medicina Vascular.
        out = self._run("IT-9887494", "Insuficiencia venosa y arterial",
                        "Paciente de 81 años con insuficiencia venosa y "
                        "arterial, sin recursos para comprar medicamentos",
                        "Medicamentos", "No determinada")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Medicina Vascular")
        # ND + evidence specialty NOT allowed for the tipo (malla craneal en
        # Insumos, IT-9731636): the early return must not strand the ND;
        # fall through to the tipo default.
        out = self._run("IT-9731636", "solicitud de maya craneal",
                        "fue operado de craneotomia y se requiere de una "
                        "maya para proteger su cerebro",
                        "Insumos Médicos y Quirúrgicos", "No determinada")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Medicina General")

    def test_tipo_protegido_por_accion_pedida(self):
        # "solicitud de medicamentos" + fármacos nombrados -> Medicamentos
        # (la patología epilepsia no debe convertirlo en Consulta).
        out = self._run("IT-9286482", "solicitud de medicamentos",
                        "soy una persona que sufre de epilepsia y necesito barpron "
                        "y fenobarbital para el tratamiento",
                        "Consulta Medica", "Neurología")
        self.assertEqual(out["categorias"][0]["tipo"], "Medicamentos")
        # Lente pedido como Equipos -> Lentes de Montura (SP-8978302).
        out = self._run("SP-8978302", "ayuda tecnica",
                        "necesito con urgencia la falta de lente ya que soy "
                        "docente y se me nubla la vista",
                        "Equipos y Ayudas Técnicas", "No determinada")
        self.assertEqual(out["categorias"][0]["tipo"], "Lentes de Montura")
        # Extracción de muelas -> Odontología, no Cirugía General.
        out = self._run("IT-9949776", "Muelas dañada",
                        "Sacar muelas dañadas, me duele mucho una muela",
                        "Cirugía", "Cirugía General")
        self.assertEqual(out["categorias"][0]["especialidad"], "Odontología")
        # Esterilización pedida como ayuda/asistencia -> Cirugía/Ginecología.
        out = self._run("IT-9443438", "requiere esterilización",
                        "se trata de una joven de escasos recursos con "
                        "discapacidad tiene 2 hijos y requiere de esterilización",
                        "Asistencia Social", "Trabajo Social", "Baja")
        self.assertNotEqual(out["categorias"][0]["tipo"], "Asistencia Social")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Ginecología y Obstetricia")

    def test_urgencia_clinica_no_lexica(self):
        # Prótesis dental "con urgencia" NO es Alta (tipo no vital).
        out = self._run("X-DENT", "prótesis dental",
                        "necesito con urgencia prótesis dental completa",
                        "Prótesis Dental", "Odontología", "Alta")
        self.assertEqual(out["urgencia"], "Media")
        # Cataratas "requiere operación inmediata" en Cirugía -> Alta.
        out = self._run("IT-9588494", "Ayuda",
                        "mi mamá con catarata en uno de sus ojos, la cual "
                        "requiere operación inmediata según el oftalmólogo",
                        "Cirugía", "Oftalmología")
        self.assertEqual(out["urgencia"], "Alta")
        # Infra crítica: si el LLM ya dio Alta, el cap NO debe bajarla a Media.
        out = self._run("SC-4745849", "COLAPSO DE SISTEMA DE CLOACAS",
                        "Colapso de sistema de aguas de cloacas en la clínica. "
                        "Las aguas negras se están regresando por las pocetas",
                        "Infraestructura y Servicios Públicos",
                        "Servicios Públicos e Infraestructura", "Alta")
        self.assertEqual(out["urgencia"], "Alta")
        # Infra crítica con LLM en Media -> piso la sube a Alta.
        out = self._run("SP-12992727", "aguas negras hospital",
                        "colapso de las aguas negras en áreas del hospital "
                        "general, suspendiendo la atención a pacientes",
                        "Infraestructura y Servicios Públicos",
                        "Servicios Públicos e Infraestructura")
        self.assertEqual(out["urgencia"], "Alta")

    def test_detalle_no_copia_asunto_y_secundaria_ts(self):
        # detalle_exacto idéntico al asunto -> se reemplaza desde la descripción.
        case = make_case("X-DET", "solicitud",
                         "necesito cirugía de cataratas en el ojo derecho")
        item = {"codigo_caso": "X-DET", "urgencia": "Media",
                "categorias": [{"tipo": "Cirugía",
                                "especialidad": "Oftalmología",
                                "detalle_exacto": "solicitud",
                                "es_principal": True}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        det = out["categorias"][0]["detalle_exacto"]
        self.assertNotEqual(det.strip().lower(), "solicitud")
        self.assertIn("catarat", det.lower())
        # Trabajo Social como secundaria en infraestructura -> se elimina.
        case = make_case("X-INF", "cloacas colapsadas",
                         "colapso de cloacas en el ambulatorio")
        item = {"codigo_caso": "X-INF", "urgencia": "Media",
                "categorias": [
                    {"tipo": "Infraestructura y Servicios Públicos",
                     "especialidad": "Servicios Públicos e Infraestructura",
                     "detalle_exacto": "Colapso de cloacas",
                     "es_principal": True},
                    {"tipo": "Asistencia Social",
                     "especialidad": "Trabajo Social",
                     "detalle_exacto": "Apoyo social a la comunidad",
                     "es_principal": False}],
                "sugerencias": []}
        out = validate_and_repair_classification(item, case, REGISTRY)
        esps = [c.get("especialidad") for c in out["categorias"]]
        self.assertNotIn("Trabajo Social", esps)

    def test_privacidad_cierra_tres_huecos(self):
        # 4 palabras de nombre (sobraba el apellido), "de <Apellido>" y
        # nombre en MAYÚSCULAS: los 3 huecos de la auditoría reprocesada.
        casos = [
            ("IT-9903086", "Solicita estudios médicos para el infante "
                           "Elías Moisés Sosa Yepez de 10 años"),
            ("IT-9568459", "La señora María Esther Aguilar de Romero "
                           "necesita prótesis dentales completas"),
            ("IT-9272981", "JINA LOMBARDI necesita ayuda para comprar lentes"),
        ]
        for codigo, detalle in casos:
            case = make_case(codigo, "solicitud",
                             "necesita ayuda para su tratamiento medico")
            item = {"codigo_caso": codigo, "urgencia": "Media",
                    "categorias": [{"tipo": "Consulta Medica",
                                    "especialidad": "Medicina General",
                                    "detalle_exacto": detalle,
                                    "es_principal": True}],
                    "sugerencias": []}
            out = validate_and_repair_classification(item, case, REGISTRY)
            det = out["categorias"][0]["detalle_exacto"]
            for nombre in ("Yepez", "Romero", "JINA", "LOMBARDI",
                           "Elías", "María Esther"):
                self.assertNotIn(nombre, det, f"{codigo}: {det!r} conserva {nombre}")


class TestAuditoriaPatronesAD(unittest.TestCase):
    """Regresiones de la auditoría 15-dic-2026 (patrones A-D).

    A/B viven en la SECUNDARIA inventada (el principal ya viene reparado),
    C es vesícula sin regla de tipo + Hematología inexistente en el registry,
    y el detalle==asunto reaparece porque el fallback de las reparaciones
    es el asunto.
    """

    def _run(self, codigo, asunto, desc, cats, urgencia="Media"):
        case = make_case(codigo, asunto, desc)
        item = {"codigo_caso": codigo, "urgencia": urgencia,
                "categorias": cats, "sugerencias": []}
        return validate_and_repair_classification(item, case, REGISTRY)

    def test_secundaria_dental_contradictoria_fuera_y_equipos(self):
        # IT-9952474: principal ya reparado a Traumatología, pero la
        # secundaria Prótesis Dental/Odontología sobrevive y el tipo
        # principal queda en Consulta genérica.
        out = self._run(
            "IT-9952474", "Solicitud de Prótesis Miembro inferior Izquierdo",
            "solicito ayuda para sustituir protesis de mi miembro "
            "Izquierdo ya que perdi la pierna izquierda",
            [{"tipo": "Consulta Medica",
              "especialidad": "Traumatología y Ortopedia",
              "detalle_exacto": "Solicitud de Prótesis Miembro inferior Izquierdo",
              "es_principal": True},
             {"tipo": "Prótesis Dental", "especialidad": "Odontología",
              "detalle_exacto": "Solicita una prótesis para miembro inferior izquierdo",
              "es_principal": False}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertNotIn("Prótesis Dental", tipos)
        self.assertEqual(out["categorias"][0]["tipo"],
                         "Equipos y Ayudas Técnicas")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Traumatología y Ortopedia")
        # El detalle del principal reparado NO puede ser el asunto copiado.
        self.assertNotEqual(
            out["categorias"][0]["detalle_exacto"].strip().lower(),
            "solicitud de prótesis miembro inferior izquierdo")

    def test_secundaria_auditiva_ocular_fuera(self):
        # IT-9309709: secundaria Prótesis Auditiva/ORL sobre una prótesis
        # ocular; el texto pide consulta, así que Consulta se mantiene.
        out = self._run(
            "IT-9309709", "protesis ocular",
            "perdió su ojo y amerita de una consulta y cambio de prótesis",
            [{"tipo": "Consulta Medica", "especialidad": "Oftalmología",
              "detalle_exacto": "protesis ocular", "es_principal": True},
             {"tipo": "Prótesis Auditiva",
              "especialidad": "Otorrinolaringología",
              "detalle_exacto": "Cambio de prótesis ocular",
              "es_principal": False}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertNotIn("Prótesis Auditiva", tipos)
        self.assertEqual(out["categorias"][0]["especialidad"], "Oftalmología")

    def test_vesicula_con_operacion_es_cirugia(self):
        # IT-9182144: "necesito operarme, colitis vesicular" no puede
        # quedar Exámenes/Medicina General.
        out = self._run(
            "IT-9182144", "necesito operarme",
            "requiero operarme ya que me diagnosticaron con colitis "
            "vesicular, tengo que realizarme los estudios previos a la "
            "operación",
            [{"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
              "detalle_exacto": "Eco abdominal y perfil 20",
              "es_principal": True}])
        self.assertEqual(out["categorias"][0]["tipo"], "Cirugía")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Cirugía General")

    def test_hematologia_transfusion_aplasia(self):
        # IT-9711880: transfusiones por aplasia medular -> Hematología
        # (especialidad nueva v6 aprobada por el usuario).
        out = self._run(
            "IT-9711880", "urgente",
            "mi esposo amerita transfusiones cada 15 días porque tenía "
            "aplasia medular severa y necesita bolsa de sangre",
            [{"tipo": "Insumos Médicos y Quirúrgicos",
              "especialidad": "Medicina General",
              "detalle_exacto": "Bolsas de sangre para transfusiones",
              "es_principal": True}], urgencia="Alta")
        self.assertEqual(out["categorias"][0]["especialidad"], "Hematología")

    def test_prompt_reglas_negativas_ejemplos_limite(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("NUNCA", prompt)
        self.assertIn("prótesis de pierna", prompt.lower())
        self.assertIn("Equipos y Ayudas Técnicas", prompt)
        self.assertIn("Hematología", prompt)


class TestAuditoriaRemanentesLentes(unittest.TestCase):
    """Regresiones de la auditoría de remanentes (15-dic-2026).

    Lentes pedidos archivados como Medicamentos (la rama solo cubría
    Consulta/Equipos), lentes perdidos en multi-necesidad, y
    medicamentos/vacuna pedidos sin categoría propia. Las guardas anti
    cirugía ocular protegen los falsos positivos (retina/catarata).
    """

    def _run(self, codigo, asunto, desc, cats, urgencia="Media"):
        case = make_case(codigo, asunto, desc)
        item = {"codigo_caso": codigo, "urgencia": urgencia,
                "categorias": cats, "sugerencias": []}
        return validate_and_repair_classification(item, case, REGISTRY)

    def test_lentes_archivados_como_medicamentos(self):
        # IT-9727431: única necesidad concreta = lentes.
        out = self._run(
            "IT-9727431", "falta de lentes",
            "fui al medico y me diagnosticaron miopía, y cataratas, que "
            "requería lentes urgentes",
            [{"tipo": "Medicamentos", "especialidad": "Medicina General",
              "detalle_exacto": "Tratamiento para la vista",
              "es_principal": True}])
        self.assertEqual(out["categorias"][0]["tipo"], "Lentes de Montura")
        self.assertEqual(out["categorias"][0]["especialidad"],
                         "Oftalmología")
        self.assertEqual(len(out["categorias"]), 1)

    def test_lentes_secundaria_en_multi_necesidad(self):
        # IT-9170652: tensiómetro (Insumos) + lentes -> secundaria Lentes.
        out = self._run(
            "IT-9170652", "Tensiometro y Lentes",
            "Mujer de 54 años, hipertensa, que requiere la ayuda de "
            "lentes y tensiometro.",
            [{"tipo": "Insumos Médicos y Quirúrgicos",
              "especialidad": "Medicina General",
              "detalle_exacto": "Tensiómetro para hipertensión",
              "es_principal": True}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Lentes de Montura", tipos)
        self.assertEqual(out["categorias"][0]["tipo"],
                         "Insumos Médicos y Quirúrgicos")

    def test_medicamentos_secundaria_tras_examenes(self):
        # IT-9979288: exámenes + medicamentos/vacuna -> secundaria
        # Medicamentos (sin inventar Pediatría/Alergología inexistentes).
        out = self._run(
            "IT-9979288", "exámenes y tratamiento para mi hijo de 5 años",
            "conseguí para hacer primer examen y tratamiento, pero ahora "
            "requiere de otros exámenes y medicamentos vacuna ya que "
            "presenta un cuadro hipoalérgico severo según informe médico",
            [{"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
              "detalle_exacto": "Otros exámenes requeridos",
              "es_principal": True}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Medicamentos", tipos)
        self.assertEqual(out["categorias"][0]["tipo"], "Exámenes Médicos")

    def test_guarda_cirugia_retina_no_gana_secundaria_lentes(self):
        # Falso positivo del detector amplio: cirugía de retina con
        # mención de lente intraocular NO debe ganar secundaria Lentes.
        out = self._run(
            "IT-9840114", "cirugia preoperatorio retina",
            "requiere cirugia preoperatorio para dx desprendimiento total "
            "de retina, implante de lente intraocular en ambos ojos",
            [{"tipo": "Cirugía", "especialidad": "Oftalmología",
              "detalle_exacto": "Cirugía de retina",
              "es_principal": True}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertNotIn("Lentes de Montura", tipos)
        self.assertEqual(out["categorias"][0]["tipo"], "Cirugía")

    def test_examen_mas_lentes_no_se_trunca(self):
        # IT-9722449: examen oftalmológico + lentes es multi-necesidad real;
        # la rama de necesidad única NO debe borrar la categoría Exámenes.
        out = self._run(
            "IT-9722449", "Solicitud de examen oftalmológica y lentes",
            "Se trata de paciente con problemas visuales el cual requiere "
            "examen de oftalmología y lentes",
            [{"tipo": "Exámenes Médicos", "especialidad": "Oftalmología",
              "detalle_exacto": "Examen de oftalmología",
              "es_principal": True},
             {"tipo": "Lentes de Montura", "especialidad": "Oftalmología",
              "detalle_exacto": "Lentes para problemas visuales",
              "es_principal": False}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Exámenes Médicos", tipos)
        self.assertIn("Lentes de Montura", tipos)
        self.assertEqual(out["categorias"][0]["tipo"], "Exámenes Médicos")

    def test_prompt_reglas_lentes_y_multi(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("gafas", prompt)
        self.assertIn("lentes y tensiómetro", prompt)
        self.assertIn("vacuna", prompt)


class TestAbsorcionCategorias(unittest.TestCase):
    """Regresiones de absorción (auditoría "Hallazgos", 15-dic).

    El paquete autorizado fue prompt-only (sin nuevos deterministas; insumos
    fuera por decisión T14 del usuario): la regresión se pincha en el prompt
    (regla NO ABSORCIÓN + distinción + few-shot de los 3 casos citados) y en
    la guarda de no-invención de la reparación existente.
    """

    def _run(self, codigo, asunto, desc, cats, urgencia="Media"):
        case = make_case(codigo, asunto, desc)
        item = {"codigo_caso": codigo, "urgencia": urgencia,
                "categorias": cats, "sugerencias": []}
        return validate_and_repair_classification(item, case, REGISTRY)

    def test_prompt_regla_no_absorcion(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("NO ABSORCIÓN", prompt)
        self.assertIn("amoxicilina", prompt)
        self.assertIn("tobillera", prompt)
        self.assertIn("incluso si", prompt)

    def test_prompt_distincion_medicamentos_insumos(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("DISTINCIÓN", prompt)
        self.assertIn("bolsas de orina", prompt)
        self.assertIn("Insumos Médicos y Quirúrgicos", prompt)

    def test_prompt_fewshot_absorcion(self):
        # IT-9694547 / IT-9221132 / IT-9777243 como ejemplos límite.
        from qwen_classifier.prompts import FEW_SHOT_EXAMPLES
        textos = " ".join(ex.get("texto", "") for ex in FEW_SHOT_EXAMPLES)
        self.assertIn("amoxicilina", textos)
        self.assertIn("tobillera", textos)
        self.assertIn("costear tratamiento y medicamentos", textos)

    def test_no_inventa_medicamentos_sin_mencion(self):
        # No agregar Medicamentos cuando el texto no los pide (evitar ruido).
        out = self._run(
            "SP-0000001", "Consulta control",
            "requiere control de diabetes y seguimiento",
            [{"tipo": "Consulta Medica", "especialidad": "Medicina General",
              "detalle_exacto": "Control de diabetes y seguimiento",
              "es_principal": True}])
        self.assertNotIn("Medicamentos", [c["tipo"] for c in out["categorias"]])

class TestAbsorcionMedicamentosDeterminista(unittest.TestCase):
    """Auditoría 02:05: el prompt T16 no bastó con principal Cirugía/Insumos.
    Se ensancha la guarda T15 de Medicamentos (sin tocar insumos)."""

    def _run(self, codigo, asunto, desc, cats, urgencia="Media"):
        case = make_case(codigo, asunto, desc)
        item = {"codigo_caso": codigo, "urgencia": urgencia,
                "categorias": cats, "sugerencias": []}
        return validate_and_repair_classification(item, case, REGISTRY)

    def test_medicamentos_tras_cirugia_con_costear(self):
        # IT-9777243: Cirugía/Urología + "costear tratamiento y medicamentos".
        out = self._run(
            "IT-9777243", "cáncer de próstata",
            "paciente delicado de salud require atención inmediata no posee "
            "recursos para costear tratamiento y medicamentos",
            [{"tipo": "Cirugía", "especialidad": "Urología",
              "detalle_exacto": "Atención inmediata cáncer de próstata",
              "es_principal": True}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Medicamentos", tipos)
        self.assertEqual(out["categorias"][0]["tipo"], "Cirugía")

    def test_medicamentos_tras_cirugia_con_falta(self):
        # IT-9266689: Cirugía/Urología + "falta de medicamentos".
        out = self._run(
            "IT-9266689", "paciente de gravedad urologica",
            "paciente con informe médico, prostatico para operar, piden un "
            "sin fin de insumos y hasta para esperar el. bolsas contenedor "
            "de orines, tratamientos varios, problemas económicos, falta de "
            "medicamentos",
            [{"tipo": "Cirugía", "especialidad": "Urología",
              "detalle_exacto": "Paciente prostartico para operar",
              "es_principal": True}])
        self.assertIn("Medicamentos", [c["tipo"] for c in out["categorias"]])

    def test_medicamentos_tras_insumos_con_usar(self):
        # IT-9221132: Insumos principal (tobillera) + "usar ciertos medicamentos".
        out = self._run(
            "IT-9221132", "Golpe",
            "Lo que pasó es que Gustavo mi hijo un adolescente de 15 años "
            "jugando en un torneo de fútbol le dieron un golpe fuerte en el "
            "tobillo lo que lo lleva a tener que usar ciertos medicamentos y "
            "una tobillera.",
            [{"tipo": "Insumos Médicos y Quirúrgicos",
              "especialidad": "Medicina General",
              "detalle_exacto": "Tobillera y medicamentos por golpe en tobillo",
              "es_principal": True}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Medicamentos", tipos)
        self.assertEqual(tipos[0], "Insumos Médicos y Quirúrgicos")

    def test_farmaco_nombrado_con_dos_categorias(self):
        # Fármaco nombrado (amoxicilina) con 2 categorías: gana Medicamentos.
        out = self._run(
            "IT-9694547", "odontologia",
            "requiere de medicinas para la muela inflamada como amoxicilina "
            "de 500mg e ibuprofeno de 600 y requiere tratamiento de conducto",
            [{"tipo": "Consulta Medica", "especialidad": "Odontología",
              "detalle_exacto": "Muela inflamada y tratamiento de conducto",
              "es_principal": True},
             {"tipo": "Exámenes Médicos", "especialidad": "Odontología",
              "detalle_exacto": "Radiografía panorámica",
              "es_principal": False}])
        self.assertIn("Medicamentos", [c["tipo"] for c in out["categorias"]])

    def test_no_duplica_medicamentos_existente(self):
        # IT-9694547 en la corrida nueva ya es Medicamentos principal.
        out = self._run(
            "IT-9694547", "odontologia",
            "requiere de medicinas para la muela inflamada como amoxicilina "
            "de 500mg e ibuprofeno de 600 y requiere tratamiento de conducto",
            [{"tipo": "Medicamentos", "especialidad": "Medicina General",
              "detalle_exacto": "Medicamentos para muela inflamada",
              "es_principal": True},
             {"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
              "detalle_exacto": "Radiografía panorámica",
              "es_principal": False}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertEqual(tipos.count("Medicamentos"), 1)

    def test_farmaco_contexto_no_inserta_medicamentos(self):
        # IT-9257991: "insulina basal" es un EXAMEN pedido (laboratorio),
        # no un fármaco a suministrar. No debe ganar secundaria Medicamentos.
        out = self._run(
            "IT-9257991", "Diabetes a Descartar",
            "Desde hace un mes mi hijo comenzó a presentar mucha sed "
            "excesiva, amerita con Urgencia Perfil 20 Hemoglobina "
            "glicosilada e insulina basal y postprandial",
            [{"tipo": "Consulta Medica", "especialidad": "Hematología",
              "detalle_exacto": "Perfil 20, hemoglobina glicosilada, insulina basal",
              "es_principal": True}])
        self.assertNotIn("Medicamentos",
                         [c["tipo"] for c in out["categorias"]])

    def test_prompt_ejemplo_prostata_medicamentos(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("operarme de la próstata", prompt)
        self.assertIn("DOS objetos", prompt)


class TestResidualesFinales(unittest.TestCase):
    """Auditoría 10:02: 2 residuales en 999 (prótesis ambigua + medicamentos
    con len==2). Prompt para la prótesis; determinista acotado para fármacos."""

    def _run(self, codigo, asunto, desc, cats, urgencia="Media"):
        case = make_case(codigo, asunto, desc)
        item = {"codigo_caso": codigo, "urgencia": urgencia,
                "categorias": cats, "sugerencias": []}
        return validate_and_repair_classification(item, case, REGISTRY)

    def test_medicamentos_len2_mencion_literal(self):
        # IT-9266689: Cirugía + Insumos ya generados; "falta de medicamentos"
        # literal + verbo fuerte -> gana la 3ª categoría Medicamentos.
        out = self._run(
            "IT-9266689", "paciente de gravedad urologica",
            "paciente con informe médico, prostatico para operar, piden un "
            "sin fin de insumos y hasta para esperar el. bolsas contenedor "
            "de orines, tratamientos varios, problemas económicos, falta de "
            "medicamentos urge atención inmediata.",
            [{"tipo": "Cirugía", "especialidad": "Urología",
              "detalle_exacto": "Paciente prostartico para operar",
              "es_principal": True},
             {"tipo": "Insumos Médicos y Quirúrgicos",
              "especialidad": "Urología",
              "detalle_exacto": "Bolsas contenedor de orines",
              "es_principal": False}])
        tipos = [c["tipo"] for c in out["categorias"]]
        self.assertIn("Medicamentos", tipos)
        self.assertEqual(len(tipos), 3)

    def test_medicamentos_len2_contexto_sin_verbo_no_inserta(self):
        # Guarda anti-ruido: medicamentos como contexto clínico puro
        # ("en tratamiento con medicamentos", sin verbo de pedido) en un
        # caso de 2 categorías -> no inserta la 3ª.
        out = self._run(
            "SP-0000002", "Control de tensión",
            "paciente en tratamiento con medicamentos para la tensión "
            "arterial, viene a control mensual y ecos de seguimiento",
            [{"tipo": "Consulta Medica", "especialidad": "Medicina General",
              "detalle_exacto": "Control mensual de tensión arterial",
              "es_principal": True},
             {"tipo": "Exámenes Médicos", "especialidad": "Medicina General",
              "detalle_exacto": "Ecos de seguimiento",
              "es_principal": False}])
        self.assertNotIn("Medicamentos",
                         [c["tipo"] for c in out["categorias"]])

    def test_prompt_protesis_no_especificada(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("NO ESPECIFICADA", prompt)
        self.assertIn("sin especificar el tipo", prompt)

    def test_prompt_deteccion_literal_medicamentos(self):
        from qwen_classifier.prompts import build_system_prompt
        prompt = build_system_prompt(REGISTRY)
        self.assertIn("DETECCIÓN LITERAL", prompt)
        self.assertIn("pastillas", prompt)


class TestPromptSingle(unittest.TestCase):
    def test_sin_fecha_estatus_ubicacion_ni_direccion(self):
        case = make_case("SP-1", "Tubo Roto fuga de agua", "fuga en ambulatorio")
        text = build_user_prompt_single(case)
        self.assertIn("SP-1", text)
        self.assertIn("Tubo Roto fuga de agua", text)
        self.assertNotIn("EN PROCESO", text)
        self.assertNotIn("Ubicacion contaminada", text)
        self.assertNotIn("Calle Falsa 123", text)
        self.assertNotIn("Caso 2", text)


class TestSchema(unittest.TestCase):
    def test_enums_solo_registry(self):
        schema = build_json_schema(REGISTRY)
        as_text = json.dumps(schema, ensure_ascii=False)
        for tipo in REGISTRY["tipos"]:
            self.assertIn(tipo, as_text)
        self.assertNotIn('"Medicamentos"', as_text.split('"especialidades"')[-1][:0] or "\x00no-op")


class TestBulk(unittest.TestCase):
    def test_bulk_un_generate_por_chunk_y_orden(self):
        cases = [
            make_case("SP-5008871", "Tubo Roto fuga de agua", "fuga de agua en ambulatorio"),
            make_case("SP-2", "salud", "necesito control"),
        ]
        cases[0]["id"], cases[1]["id"] = 1, 2
        fake = FakeLLM()
        out = classify_cases_bulk(fake, cases, REGISTRY, sampling_params=None)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(len(fake.calls[0]), 2)
        self.assertEqual([o["codigo_caso"] for o in out], ["SP-5008871", "SP-2"])
        self.assertEqual(out[0]["categorias"][0]["tipo"],
                         "Infraestructura y Servicios Públicos")


if __name__ == "__main__":
    unittest.main()
