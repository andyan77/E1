"""Keep private controller records out of public Actions logs and candidate execution."""
from pathlib import Path
import unittest


WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


class WorkflowAuthorizationBoundaryTests(unittest.TestCase):
    def test_raw_authorizations_use_masked_secret_and_separate_digest(self):
        cases = (
            ("trusted-regression.yml", "E1_STATE_AUTHORIZATION", 1),
            ("formal-release.yml", "E1_CONTROLLER_AUTHORIZATION", 2),
        )
        for filename, name, uses in cases:
            with self.subTest(filename=filename):
                workflow = (WORKFLOWS / filename).read_text(encoding="utf8")
                self.assertEqual(workflow.count(f"secrets.{name} }}"), uses)
                self.assertEqual(workflow.count(f"vars.{name}_SHA256 }}"), uses)
                self.assertNotIn(f"vars.{name} }}", workflow)
                self.assertNotIn("pull_request_target:", workflow)

    def test_public_engineering_has_no_private_authority_input(self):
        workflow = (WORKFLOWS / "engineering.yml").read_text(encoding="utf8")
        self.assertNotIn("E1_STATE_AUTHORIZATION", workflow)
        self.assertNotIn("E1_CONTROLLER_AUTHORIZATION", workflow)
