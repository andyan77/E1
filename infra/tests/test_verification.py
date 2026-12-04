"""Exercise real CLI behavior and reject forged, stale or incomplete evidence."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from infra.verification import digest, validate_report, verify_module


ROOT = Path(__file__).resolve().parents[2]
C2 = "deliveries/C2/C2_CODEX_ENGINEER_001"
CANDIDATE_SHA = "1" * 40
VERIFIER_SHA = "2" * 40
ASSERTIONS = [
    "C2.S03.same_grade_preference",
    "C2.CLI.reject_out_of_scope",
    "C2.S03.reject_boolean_grade",
    "C2.ENGR_N01.model_alias",
    "C2.ENGR_N01.reject_human_alias",
    "C2.CLI.reject_unknown_operation",
]


def registration():
    refs = [("02_SEMANTIC_CONTRACT.md", ["S03", "S11"]),
            (C2 + "/INTERFACE.md", ["professional_record", "CLI"]),
            ("deliveries/W2/W2_FINAL_ACCEPTANCE/frozen_spec_index.json", ["ENGR-N01"])]
    return {"module_id": "C2", "status": "IMPLEMENTED", "source_paths": [C2 + "/rc3"],
            "contract_refs": [{"path": path, "sha256": digest(ROOT / path), "clauses": clauses}
                              for path, clauses in refs],
            "verification": {"entrypoint": "infra/checks/c2.py", "required_assertions": ASSERTIONS,
                             "timeout_seconds": 15}}


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory(prefix="e1-verification-")
        cls.root = Path(cls.workspace.name)
        cls.module = registration()
        verified = verify_module(cls.module, ROOT, ROOT, cls.root / "positive",
                                 CANDIDATE_SHA, VERIFIER_SHA)
        cls.report_path, cls.report_sha256 = verified["path"], verified["sha256"]
        cls.report = json.loads(cls.report_path.read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.workspace.cleanup()

    def validate(self, path=None, **changes):
        args = {"module": self.module, "candidate_root": ROOT, "trusted_root": ROOT,
                "candidate_sha": CANDIDATE_SHA, "verifier_sha": VERIFIER_SHA,
                "expected_run_id": self.report["run_id"], "expected_report_sha256": self.report_sha256}
        args.update(changes)
        return validate_report(path or self.report_path, **args)

    def modified_report(self, change):
        value = deepcopy(self.report)
        change(value)
        path = self.report_path.with_name(self.id().rsplit(".", 1)[-1] + ".json")
        path.write_text(json.dumps(value), encoding="utf8")
        return path

    def fake_candidate(self, code):
        root = self.root / self.id().rsplit(".", 1)[-1]
        package = root / C2 / "rc3"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf8")
        (package / "__main__.py").write_text(code, encoding="utf8")
        return root

    def test_real_public_c2_contract_and_compatibility(self):
        report = self.validate()
        self.assertEqual(report["status"], "PASS")
        self.assertEqual({x["assertion_id"] for x in report["assertions"]}, set(ASSERTIONS))
        self.assertEqual({x["exit_code"] for x in report["assertions"]}, {0, 2})
        self.assertEqual({x["status"] for x in report["assertions"]}, {"PASS"})

    def test_exit_zero_and_candidate_pass_label_do_not_prove_behavior(self):
        candidate = self.fake_candidate('print(\'{"status":"PASS","result":{}}\')\n')
        output = self.root / "wrong-output"
        with self.assertRaisesRegex(ValueError, "independent verification failed"):
            verify_module(self.module, candidate, ROOT, output, CANDIDATE_SHA, VERIFIER_SHA)
        report = json.loads(next(output.rglob("report.json")).read_bytes())
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(all(row["status"] == "FAIL" for row in report["assertions"]))

    def test_empty_checker_cannot_pass(self):
        class EmptyChecker:
            @staticmethod
            def verify(context):
                pass
        with patch("infra.verification._load_checker", return_value=EmptyChecker):
            with self.assertRaisesRegex(ValueError, "independent verification failed"):
                verify_module(self.module, ROOT, ROOT, self.root / "empty", CANDIDATE_SHA, VERIFIER_SHA)

    def test_missing_mandatory_assertion_cannot_pass(self):
        path = self.modified_report(lambda report: report["assertions"].pop())
        with self.assertRaisesRegex(ValueError, "Mandatory assertion IDs"):
            self.validate(path, expected_report_sha256=digest(path))

    def test_skipped_mandatory_assertion_cannot_pass(self):
        path = self.modified_report(lambda report: report["assertions"][0].update(status="SKIPPED"))
        with self.assertRaisesRegex(ValueError, "did not pass"):
            self.validate(path, expected_report_sha256=digest(path))

    def test_wrong_candidate_or_verifier_sha_is_rejected(self):
        for field in ("candidate_sha", "verifier_sha"):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "Stale or unbound"):
                    self.validate(**{field: "3" * 40})

    def test_previous_attempt_report_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Stale or unbound"):
            self.validate(expected_run_id="new-attempt")

    def test_missing_report_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing verification report"):
            self.validate(self.root / "absent-report.json")

    def test_missing_evidence_cannot_pass(self):
        path = self.modified_report(lambda report: report["assertions"][0]["stdout"].update(path="absent.json"))
        with self.assertRaisesRegex(ValueError, "Missing evidence file"):
            self.validate(path, expected_report_sha256=digest(path))

    def test_source_or_contract_mismatch_cannot_pass(self):
        for field in ("source_inventory", "contracts"):
            with self.subTest(field=field):
                path = self.modified_report(lambda report: report[field][0].update(sha256="0" * 64))
                with self.assertRaises(ValueError):
                    self.validate(path, expected_report_sha256=digest(path))

    def test_rewritten_behavior_and_self_rehashed_report_are_rejected(self):
        # Same run ID, source SHA, verifier SHA and PASS fields cannot authenticate
        # rewritten stdout. The independent producer digest must remain fixed.
        stdout = self.report_path.parent / "forged-stdout.json"
        actual = json.loads((self.report_path.parent / self.report["assertions"][0]["stdout"]["path"]).read_bytes())
        actual["result"]["preference"] = "SYN-A"
        stdout.write_text(json.dumps(actual), encoding="utf8")
        path = self.modified_report(lambda report: report["assertions"][0]["stdout"].update(
            path=stdout.name, sha256=digest(stdout), bytes=stdout.stat().st_size))
        with self.assertRaisesRegex(ValueError, "independent anchor"):
            self.validate(path)

    def test_timeout_is_failure_with_evidence(self):
        candidate = self.fake_candidate("import time\ntime.sleep(20)\n")
        output = self.root / "timeout"
        with self.assertRaisesRegex(ValueError, "independent verification failed"):
            verify_module(self.module, candidate, ROOT, output, CANDIDATE_SHA, VERIFIER_SHA, timeout_seconds=0.05)
        report = json.loads(next(output.rglob("report.json")).read_bytes())
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(all(row["reason"] == "TIMEOUT" for row in report["assertions"]))

    def test_queued_registration_does_not_bypass_present_implementation(self):
        module = deepcopy(self.module)
        module["status"] = "QUEUED"
        verified = verify_module(module, ROOT, ROOT, self.root / "queued", CANDIDATE_SHA, VERIFIER_SHA)
        report = json.loads(verified["path"].read_bytes())
        self.assertEqual({row["assertion_id"] for row in report["assertions"]}, set(ASSERTIONS))

    def test_unimplemented_module_cannot_claim_pass(self):
        module = deepcopy(self.module)
        module["module_id"] = "W4"
        module["source_paths"] = ["modules/w4"]
        module["status"] = "QUEUED"
        with self.assertRaisesRegex(ValueError, "Required module source is absent"):
            verify_module(module, ROOT, ROOT, self.root / "not-implemented", CANDIDATE_SHA, VERIFIER_SHA)


if __name__ == "__main__":
    unittest.main()
