"""Checks that apply to the current project handoff, never historical W3 input."""
import shutil
import tempfile
import unittest
from pathlib import Path

import pipeline


class ProjectContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("00_START_HERE.md", "01_IMPLEMENTATION_PLAN.md", "02_SEMANTIC_CONTRACT.md",
                     "03_STATE.json", "AGENTS.md"):
            shutil.copyfile(pipeline.ROOT / name, self.root / name)
        for directory in ("infra", "templates", "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001"):
            shutil.copytree(pipeline.ROOT / directory, self.root / directory)
    def test_current_project_context_resolves(self):
        context = pipeline.project_context(self.root)
        self.assertEqual(context["scope"], "JF-1.0")
        self.assertTrue(context["active_tasks"])
    def test_drift_of_role_consumer_link_is_rejected(self):
        role = self.root / "AGENTS.md"
        role.write_text(role.read_text().replace("02_SEMANTIC_CONTRACT.md", "other.md"))
        with self.assertRaisesRegex(ValueError, "Canonical scope reference"):
            pipeline.project_context(self.root)
    def test_actual_executed_evaluator_source_drift_is_rejected(self):
        kernel = self.root / "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/KERNEL.md"
        kernel.write_text(kernel.read_text() + "\nchanged\n")
        with self.assertRaisesRegex(ValueError, "Actual run source mismatch"):
            pipeline.project_context(self.root)

    def test_incomplete_actual_submission_is_rejected(self):
        path = self.root / "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/receipt.json"
        receipt = pipeline.read(path)
        receipt["materials_read"] = []
        path.write_text(pipeline.json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "actual model, materials"):
            pipeline.project_context(self.root)
