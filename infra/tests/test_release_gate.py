"""Synthetic authorization fixtures exercise logic only; no real publication."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_gate


def encoded(value):
    return json.dumps(value, sort_keys=True).encode("utf8")


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.state = {"state_revision": 25, "semantic_version": "0.2.0",
                      "tasks": [{"task_id": k, "status": "ACCEPTED"}
                                for k in ("W3", "W4", "M1", "R1")]}
        self.receipt = {"state_revision": 25, "release_tag": "e1-v0.1.0",
                        "professional_acceptance_sha256": "b" * 64,
                        "verified_results_sha256": "c" * 64}
        self.record = {"authority": "CTRL-E1-003", "status": "FORMAL_RELEASE_AUTHORIZED",
                       "decision_id": "SYNTHETIC_TEST_ONLY", "commit_sha": self.sha,
                       "semantic_version": "0.2.0", **self.receipt,
                       "release_bundle_manifest_sha256": sha256(encoded(self.receipt)).hexdigest()}
        self.raw = encoded(self.record)
        self.arguments = dict(tag="e1-v0.1.0", sha=self.sha, ref="refs/heads/main",
                              raw=self.raw, anchor=sha256(self.raw).hexdigest(),
                              state=self.state, receipt_raw=encoded(self.receipt))
        self.branch = {"protected": True, "commit": {"sha": self.sha}}
        self.runs = {"workflow_runs": [{"head_sha": self.sha, "conclusion": "success",
                                       "head_branch": "main", "event": "push", "status": "completed"}]}
        self.statuses = [{"context": "E1 Trusted Regression", "state": "success",
                          "creator": {"login": "github-actions[bot]"},
                          "target_url": "https://github.com/andyan77/E1/actions/runs/123"}]
        self.trusted_run = {"html_url": self.statuses[0]["target_url"], "head_sha": self.sha,
                            "head_branch": "main", "event": "workflow_dispatch",
                            "path": ".github/workflows/trusted-regression.yml",
                            "display_title": "E1 Trusted Regression " + self.sha,
                            "status": "completed", "conclusion": "success"}

    def test_synthetic_allow_path_has_no_external_side_effects(self):
        with patch.object(release_gate, "api", side_effect=AssertionError("Unexpected network")):
            result = release_gate.validate_authorization(**self.arguments)
            self.assertEqual(result["commit_sha"], self.sha)
            release_gate.validate_remote(self.sha, self.branch, self.runs, self.statuses, self.trusted_run)

    def test_missing_or_incorrect_independent_anchor(self):
        for anchor in ("", "d" * 64):
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                release_gate.validate_authorization(**{**self.arguments, "anchor": anchor})

    def test_wrong_commit_tag_ref_or_version_is_rejected(self):
        for key, value in (("sha", "d" * 40), ("tag", "e1-v0.2.0"),
                           ("tag", "test-only"), ("ref", "refs/heads/feature")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                release_gate.validate_authorization(**{**self.arguments, key: value})
        for key, value in (("state_revision", 26), ("semantic_version", "0.3.0")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                release_gate.validate_authorization(**{**self.arguments, "state": {**self.state, key: value}})

    def test_evidence_receipt_tampering_is_rejected(self):
        changed = {**self.receipt, "verified_results_sha256": "d" * 64}
        with self.assertRaises(ValueError):
            release_gate.validate_authorization(**{**self.arguments, "receipt_raw": encoded(changed)})

    def test_each_open_release_task_blocks_publication(self):
        for index in range(4):
            state = copy.deepcopy(self.state)
            state["tasks"][index]["status"] = "REVISION"
            with self.subTest(task=state["tasks"][index]["task_id"]), self.assertRaises(ValueError):
                release_gate.validate_authorization(**{**self.arguments, "state": state})

    def test_absent_or_duplicate_scope_cannot_pass_vacuously(self):
        for tasks in ([], self.state["tasks"][:-1], self.state["tasks"] + [self.state["tasks"][0]]):
            with self.subTest(count=len(tasks)), self.assertRaises(ValueError):
                release_gate.validate_authorization(**{**self.arguments, "state": {**self.state, "tasks": tasks}})

    def test_changed_main_head_or_unprotected_branch_is_rejected(self):
        for branch in ({"protected": False, "commit": {"sha": self.sha}},
                       {"protected": True, "commit": {"sha": "d" * 40}}):
            with self.subTest(branch=branch), self.assertRaises(ValueError):
                release_gate.validate_remote(self.sha, branch, self.runs, self.statuses, self.trusted_run)

    def test_only_exact_successful_main_push_counts(self):
        for change in ({"head_sha": "d" * 40}, {"conclusion": "failure"},
                       {"event": "pull_request"}, {"head_branch": "feature"}):
            runs = {"workflow_runs": [{**self.runs["workflow_runs"][0], **change}]}
            with self.subTest(change=change), self.assertRaises(ValueError):
                release_gate.validate_remote(self.sha, self.branch, runs, self.statuses, self.trusted_run)

    def test_latest_engineering_failure_is_not_hidden_by_old_success(self):
        runs = {"workflow_runs": [{**self.runs["workflow_runs"][0], "conclusion": "failure"},
                                  *self.runs["workflow_runs"]]}
        with self.assertRaises(ValueError):
            release_gate.validate_remote(self.sha, self.branch, runs, self.statuses, self.trusted_run)

    def test_spoofed_workflow_status_and_stale_run_attempt_are_rejected(self):
        for change in ({"path": ".github/workflows/unrelated.yml"},
                       {"html_url": "https://github.com/andyan77/E1/actions/runs/456"},
                       {"head_sha": "d" * 40}, {"head_branch": "feature"},
                       {"display_title": "E1 Trusted Regression " + "d" * 40},
                       {"event": "pull_request"}, {"conclusion": "failure"},
                       {"status": "in_progress"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                release_gate.validate_remote(self.sha, self.branch, self.runs, self.statuses,
                                             {**self.trusted_run, **change})

    def test_missing_untrusted_or_latest_failed_regression_is_rejected(self):
        rows = [[], [{**self.statuses[0], "creator": {"login": "implementation-author"}}],
                [{**self.statuses[0], "state": "failure"}, *self.statuses]]
        for statuses in rows:
            with self.subTest(statuses=statuses), self.assertRaises(ValueError):
                release_gate.validate_remote(self.sha, self.branch, self.runs, statuses, self.trusted_run)


if __name__ == "__main__":
    unittest.main()
