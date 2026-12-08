"""Synthetic authorization fixtures exercise logic only; no real publication."""
import copy
from datetime import datetime, timezone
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


def acceptance_fixture():
    files = {"deliveries/engineering/function.md": "e" * 64}
    manifest_sha256 = sha256(json.dumps(files, separators=(",", ":")).encode()).hexdigest()
    return {
        "schema": "E1_ISSUE12_ACCEPTANCE_V1",
        "function_files": files,
        "function_manifest_sha256": manifest_sha256,
        "integration_evidence_sha256": "f" * 64,
        "deliveries": {scope: {"verdict": "PASS", "subject_sha256": manifest_sha256 if scope == "G5" else "a" * 64,
                               "receipt_sha256": sha256(scope.encode()).hexdigest()}
                       for scope in ("G0", "G1.1", "G1.2", "G2", "G3", "G4", "G5", "GR")},
        "capabilities": {name: {"verdict": "PASS", "scope": scope, "evidence_sha256": "c" * 64,
                                "receipt_sha256": sha256(scope.encode()).hexdigest()}
                         for name, scope in release_gate.F03_EVIDENCE_SCOPES.items()},
    }


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.state = {"state_revision": 25, "semantic_version": "0.2.0",
                      "tasks": [{"task_id": k, "status": "ACCEPTED"}
                                for k in ("W3", "W4", "M1", "R1")]}
        self.receipt = {"state_revision": 25, "release_tag": "e1-v0.1.0",
                        "professional_acceptance_sha256": acceptance_fixture()["deliveries"]["G5"]["receipt_sha256"],
                        "verified_results_sha256": "c" * 64, "issue12_acceptance": acceptance_fixture()}
        self.record = {"authority": release_gate.OWNER, "status": "FORMAL_RELEASE_AUTHORIZED",
                       "issued_at": "2026-12-07T00:00:00Z", "expires_at": "2026-12-08T00:00:00Z",
                       "user_instruction": "Synthetic fixture only",
                       "decision_id": "SYNTHETIC_TEST_ONLY", "commit_sha": self.sha,
                       "semantic_version": "0.2.0", **self.receipt,
                       "release_bundle_manifest_sha256": sha256(encoded(self.receipt)).hexdigest()}
        self.raw = encoded(self.record)
        self.arguments = dict(tag="e1-v0.1.0", sha=self.sha, ref="refs/heads/main",
                              raw=self.raw, anchor=sha256(self.raw).hexdigest(),
                              state=self.state, receipt_raw=encoded(self.receipt),
                              tracked_files=acceptance_fixture()["function_files"],
                              now=datetime(2026, 12, 7, 1, tzinfo=timezone.utc))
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

    def owner_arguments(self, matrix, duplicate_scope=False):
        receipt = {**self.receipt, "issue12_acceptance": matrix}
        receipt_raw = encoded(receipt)
        if duplicate_scope:
            receipt_raw = receipt_raw.replace(b'"GR": {', b'"GR": {}, "GR": {')
        record = {**self.record, "authority": release_gate.OWNER, "user_instruction": "Synthetic fixture only",
                  "issued_at": "2026-12-07T00:00:00Z", "expires_at": "2026-12-08T00:00:00Z",
                  "release_bundle_manifest_sha256": sha256(receipt_raw).hexdigest()}
        raw = encoded(record)
        return {**self.arguments, "raw": raw, "anchor": sha256(raw).hexdigest(), "receipt_raw": receipt_raw,
                "authority": release_gate.OWNER, "now": datetime(2026, 12, 7, 1, tzinfo=timezone.utc)}

    def test_owner_release_consumes_complete_issue12_acceptance(self):
        matrix = acceptance_fixture()
        self.assertEqual(release_gate.validate_authorization(**self.owner_arguments(matrix))["commit_sha"], self.sha)
        self.assertEqual(len(matrix["capabilities"]), 8)
        flaws = [
            ("deliveries", "G1.2", None),
            ("deliveries", "GR", {"verdict": "NOT_VERIFIED"}),
            ("deliveries", "G5", {"subject_sha256": "a" * 64}),
            ("deliveries", "G5", {"receipt_sha256": "b" * 64}),
            ("deliveries", "G1.2", {"receipt_sha256": matrix["deliveries"]["G1.1"]["receipt_sha256"]}),
            ("capabilities", "development_and_foresight", None),
            ("capabilities", "whole_part_tradeoffs", {"scope": "G0"}),
            ("capabilities", "openness_and_transfer", {"evidence_sha256": "missing"}),
            ("capabilities", "openness_and_transfer", {"receipt_sha256": "a" * 64}),
        ]
        for group, entry, patch in flaws:
            altered = copy.deepcopy(matrix)
            if patch is None:
                del altered[group][entry]
            else:
                altered[group][entry].update(patch)
            with self.subTest(group=group, entry=entry, patch=patch), self.assertRaises(ValueError):
                release_gate.validate_authorization(**self.owner_arguments(altered))
        with self.assertRaises(ValueError):
            release_gate.validate_authorization(**self.owner_arguments(None))
        with self.assertRaises(ValueError):
            release_gate.validate_authorization(**self.owner_arguments(matrix, duplicate_scope=True))
        with self.assertRaises(ValueError):
            release_gate.validate_authorization(**self.owner_arguments(
                {**matrix, "integration_evidence_sha256": None}))

    def test_release_binds_the_function_inventory_to_the_checked_in_files(self):
        matrix = acceptance_fixture()
        source_path = next(iter(matrix["function_files"]))
        for files in ({}, {source_path: "f" * 64}):
            with self.subTest(files=files), self.assertRaisesRegex(ValueError, "release commit"):
                release_gate.validate_authorization(**{**self.owner_arguments(matrix), "tracked_files": files})
        changed = {**matrix, "function_manifest_sha256": "f" * 64}
        changed["deliveries"]["G5"]["subject_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "verified inventory"):
            release_gate.validate_authorization(**self.owner_arguments(changed))

    def test_legacy_commander_cannot_publish_from_github(self):
        receipt = {k: v for k, v in self.receipt.items() if k != "issue12_acceptance"}
        receipt_raw = encoded(receipt)
        record = {**self.record, "authority": "CTRL-E1-003",
                  "release_bundle_manifest_sha256": sha256(receipt_raw).hexdigest()}
        raw = encoded(record)
        with self.assertRaisesRegex(ValueError, "No GitHub publishing authority"):
            release_gate.validate_authorization(**{**self.arguments, "authority": "CTRL-E1-003",
                "raw": raw, "anchor": sha256(raw).hexdigest(), "receipt_raw": receipt_raw})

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
