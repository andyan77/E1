"""Checks that apply to the current project handoff, never historical W3 input."""
import json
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
        with self.assertRaisesRegex(ValueError, "Material receipts"):
            pipeline.project_context(self.root)

    def test_declared_source_mismatch_rejected(self):
        path = self.root / "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/receipt.json"
        for field in ("core_sha256", "editorial_resource_sha256"):
            with self.subTest(field=field):
                original = path.read_bytes()
                receipt = json.loads(original)
                receipt["candidate_identity"][field] = "0" * 64
                path.write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError, "Actual run source mismatch"):
                    pipeline.project_context(self.root)
                path.write_bytes(original)

    def test_answer_and_session_mismatch_rejected(self):
        path = self.root / "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/receipt.json"
        original = path.read_bytes()
        for field in ("answer_sha256", "session_label"):
            with self.subTest(field=field):
                receipt = json.loads(original)
                if field == "answer_sha256":
                    receipt["runtime_conditions"][field] = "0" * 64
                else:
                    receipt[field] = "different-session"
                path.write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError, "actual model, session, answer"):
                    pipeline.project_context(self.root)
        path.write_bytes(original)

    def test_missing_actual_work_rejected_even_when_all_records_agree(self):
        delivery = self.root / "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001"
        for name in ("RUN-READBACK.md", "OBSERVED-RUN.md"):
            p = delivery / name
            record = pipeline.recorded_json(p)
            record["reads"] = [read for read in record["reads"] if read["file"] != "L04.jpg"]
            p.write_text("# Frozen record\n\n" + chr(96)*3 + "json\n" + json.dumps(record) + "\n" + chr(96)*3 + "\n")
        p = delivery / "receipt.json"
        receipt = pipeline.read(p)
        receipt["materials_read"] = [read for read in receipt["materials_read"] if read["file"] != "L04.jpg"]
        p.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "Required actual work"):
            pipeline.project_context(self.root)

    def test_current_action_must_agree_with_formal_state(self):
        entry = self.root / "00_START_HERE.md"
        entry.write_text(entry.read_text().replace("当前行动绑定：W3 / REVISION", "当前行动绑定：W4 / READY"))
        with self.assertRaisesRegex(ValueError, "Current action does not match active task and state"):
            pipeline.project_context(self.root)

    def test_replacement_uses_its_own_directory_materials_and_resources(self):
        previous = "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001"
        replacement = "deliveries/ENGINEERING/REPLACEMENT"
        shutil.copytree(self.root / previous, self.root / replacement)
        bundle = self.root / replacement
        entry = self.root / "00_START_HERE.md"
        entry.write_text(entry.read_text().replace(
            f"[E1-JF-DEV-0.1]({previous}/receipt.json)",
            f"[NEXT]({replacement}/receipt.json)",
        ))
        plan_path = bundle / "RUN-INPUTS.md"
        plan = pipeline.recorded_json(plan_path)
        plan["resources"] = []
        plan["works"] = [{"file": "new.png", "image_response": True}]
        plan_path.write_text(chr(96)*3 + "json\n" + json.dumps(plan) + "\n" + chr(96)*3 + "\n")

        def new_reads(rows):
            keep = {"KERNEL.md", "TASK.md", "L04.jpg"}
            return [
                {**row, "file": "new.png"} if row["file"] == "L04.jpg" else row
                for row in rows if row["file"] in keep
            ]

        for name in ("RUN-READBACK.md", "OBSERVED-RUN.md"):
            path = bundle / name
            record = pipeline.recorded_json(path)
            record["reads"] = new_reads(record["reads"])
            path.write_text("```json\n" + json.dumps(record) + "\n```\n")
        receipt_path = bundle / "receipt.json"
        receipt = pipeline.read(receipt_path)
        receipt["candidate"] = receipt["candidate_identity"]["id"] = "NEXT"
        receipt["candidate_identity"].pop("editorial_resource_sha256")
        receipt["candidate_identity"]["resources_sha256"] = {}
        receipt["materials_read"] = new_reads(receipt["materials_read"])
        receipt_path.write_text(json.dumps(receipt))

        context = pipeline.project_context(self.root)
        self.assertEqual(context["candidate"], "NEXT")
        self.assertEqual(context["call"], f"{replacement}/CALL.md")
        self.assertEqual(context["review"], f"{previous}/REVIEW-ADAPTER.md")

    def test_duplicate_development_candidate_entry_is_rejected(self):
        entry = self.root / "00_START_HERE.md"
        text = entry.read_text()
        pointer = next(line for line in text.splitlines() if line.startswith("- 当前已实跑开发候选"))
        entry.write_text(text + "\n" + pointer + "\n")
        with self.assertRaisesRegex(ValueError, "Expected one project entry"):
            pipeline.project_context(self.root)
