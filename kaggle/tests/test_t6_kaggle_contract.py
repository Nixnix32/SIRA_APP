"""T6 verifier probes promoted to regression tests (S3/S6). Stdlib only."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qwen_classifier.classifier import (  # noqa: E402
    _save_mirror,
    make_sampling_params,
    merge_case_data,
)

LEGACY_KEYS = {
    "codigo_caso", "cedula", "denunciante", "telefono", "telefono_alt",
    "estado", "municipio", "parroquia", "direccion", "asunto",
    "descripcion", "estatus", "fecha", "urgencia", "categorias",
    "sugerencias",
}


class TestKaggleContract(unittest.TestCase):
    def test_merge_contract_additive_only(self):
        merged = merge_case_data(
            {"codigo_caso": "X"},
            {"urgencia": "Media", "categorias": [], "sugerencias": []})
        self.assertEqual(set(merged) - LEGACY_KEYS,
                         {"requiere_revision", "motivo_revision"})

    def test_mirror_failure_never_raises(self):
        # A directory as target must warn, never raise.
        _save_mirror({"a": 1}, Path(__file__).parent)

    def test_notebook_kaggle_contract_paths(self):
        nb_path = Path(__file__).resolve().parents[1] / "SIRAv1.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        code = "\n".join(
            "".join(cell.get("source", []))
            for cell in nb["cells"] if cell.get("cell_type") == "code")
        all_source = "\n".join(
            "".join(cell.get("source", [])) for cell in nb["cells"])
        self.assertNotIn("/content", code)
        self.assertNotIn("google.colab", code)
        # Renamed paths (S17): no `colab` path segment, no fixed workbook name.
        self.assertNotIn('"colab"', code)
        self.assertNotIn("'colab'", code)
        self.assertNotIn("colab/qwen_classifier", all_source)
        self.assertNotIn("colab", nb.get("metadata", {}))
        self.assertNotIn("DATA 100.xlsx", all_source)
        self.assertIn("find_single_excel", code)
        self.assertIn("tensor_parallel_size=2", code)
        self.assertIn("max_num_seqs=64", code)
        self.assertIn("checkpoint_path=", code)
        self.assertIn("drive_checkpoint_path=", code)

    def test_sampling_params_plain_without_vllm(self):
        params = make_sampling_params({"tipos": [], "especialidades": []}, use_guided=True)
        self.assertEqual(params.temperature, 0.0)


if __name__ == "__main__":
    unittest.main()
