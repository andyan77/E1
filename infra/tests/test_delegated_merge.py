"""Exercise the complete state-only Git consumer with a simulated remote."""
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from infra import merge_delegated_state as merge
from infra.sign_state_review import sign_payload
from infra.state_delegation import CONFIG, CRITERIA, LEDGER, MANDATE, REVIEW, _canonical, criteria_digest
from infra.trusted_workspace import assemble
import test_owner_authority as owner
import test_trusted_workspace as fixtures

SOURCE = Path(__file__).resolve().parents[2]


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class DelegatedMergeTests(unittest.TestCase):
    def setUp(self):
        workspace = fixtures.TrustedWorkspaceTests()
        workspace.setUp()
        self.addCleanup(workspace.doCleanups)
        self.workspace = workspace
        self.now = datetime.now(timezone.utc)
        self.fixture = owner.OwnerAuthorityTests()
        self.fixture.setUp()
        self.keys = TemporaryDirectory()
        self.addCleanup(self.keys.cleanup)
        pub = {}
        for actor in ("owner", "review"):
            key = Path(self.keys.name, actor)
            subprocess.run(["/usr/bin/openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)], check=True)
            pub[actor] = b64encode(subprocess.check_output(
                ["/usr/bin/openssl", "pkey", "-in", str(key), "-pubout", "-outform", "DER"])).decode()
        workspace.write(CONFIG, _canonical(
            {"schema": "E1_STATE_DELEGATION_CONFIG_V1", "owner_public_key": pub["owner"], "revoked_grants": []}))
        criteria = {p: (SOURCE / p).read_bytes() for p in CRITERIA}
        for path, raw in criteria.items():
            workspace.write(path, raw)
        self.criteria = criteria_digest(criteria)
        self.base_state = self.fixture.cutover_state()
        self.base_raw = owner.encode(self.base_state)
        workspace.write(merge.STATE, self.base_raw)
        workspace.write(merge.PROJECTION, owner.encode(owner.owner_projection(self.base_raw, self.base_state, self.fixture.base_raw)))
        self.base = workspace.commit("Protected fixture owner state")
        self.review_keys = pub
        self.grant = sign_payload({
            "schema": MANDATE, "repository": "andyan77/E1", "issue": 12, "issued_at": stamp(self.now - timedelta(hours=1)),
            "expires_at": stamp(self.now + timedelta(hours=1)), "first_revision": 26, "last_revision": 26,
            "reviewer_id": "fixture-review", "reviewer_model": "claude-opus-5-5", "reviewer_key": pub["review"],
            "max_microusd": 4, "scopes": {"G1.1": ["CHECKPOINT"]}, "criteria_sha256": self.criteria,
        }, Path(self.keys.name, "owner"))
        self.grant_sha = sha256(self.grant).hexdigest()
        self.create_candidate()
        workspace.run_git("checkout", "--quiet", "--detach", self.base)
        self.active = self.grant_sha
        self.status_proof = f"delegated {self.grant_sha}:{sha256(self.review).hexdigest()}"
        self.mutated = False
        self.run_url = "https://github.com/andyan77/E1/actions/runs/15"
        self.run_title = f"E1 Trusted Regression {self.head}"
        self.merged_sha = "f" * 40

    def create_candidate(self, additional=None):
        w = self.workspace
        self.target = {**self.base_state, "state_revision": 26,
                       "evidence_results": [*self.base_state["evidence_results"],
                         {"schema": LEDGER, "grant_sha256": self.grant_sha, "stage": "G1.1", "criteria_sha256": self.criteria,
                          "evidence_sha256": "8"*64, "resource_sha256": "9"*64, "increment_microusd": 4}]}
        self.target_raw = owner.encode(self.target)
        self.projection = owner.encode(owner.owner_projection(self.target_raw, self.target, self.base_raw))
        w.write(merge.STATE, self.target_raw)
        w.write(merge.PROJECTION, self.projection)
        if additional:
            w.write(*additional)
        self.head = w.commit("Reviewed exact candidate fixture")
        self.review = sign_payload({
            "schema": REVIEW, "grant_sha256": self.grant_sha, "base_sha": self.base, "candidate_sha": self.head,
            "state_sha256": sha256(self.target_raw).hexdigest(), "projection_sha256": sha256(self.projection).hexdigest(),
            "stage": "G1.1", "action": "CHECKPOINT", "reviewer_id": "fixture-review", "model": "claude-opus-5-5",
            "effort": "medium", "verdict": "PASS", "reviewed_at": stamp(self.now - timedelta(seconds=1)),
            "receipt_sha256": "e"*64, "report_sha256": "c"*64, "transition": None,
        }, Path(self.keys.name, "review"))

    def request(self, route, *args):
        api = merge.API
        if route == f"{api}/git/ref/heads/main":
            return {"object": {"sha": self.base}}
        if route == f"{api}/branches/main/protection":
            data = json.loads((SOURCE / "infra/branch-protection.json").read_text())
            data["enforce_admins"] = {"enabled": data["enforce_admins"]}
            return data
        if route == f"{api}/pulls/12":
            return {"state": "closed" if self.mutated else "open", "merged": self.mutated, "draft": False,
                    "merged_at": stamp(self.now), "merge_commit_sha": self.merged_sha,
                    "head": {"sha": self.head}, "base": {"ref": "main", "repo": {"full_name": "andyan77/E1"}}}
        if route == f"{api}/actions/runs/15":
            return {"event": "workflow_dispatch", "conclusion": "success", "head_branch": "main",
                    "head_sha": self.base, "path": ".github/workflows/trusted-regression.yml", "html_url": self.run_url,
                    "display_title": self.run_title}
        if route == merge.ACTIVE_VARIABLE:
            return {"value": self.active}
        if route == f"{api}/commits/{self.head}/statuses":
            return [{"context": "E1 Trusted Regression", "state": "success", "target_url": self.run_url,
                     "description": self.status_proof, "creator": {"login": "github-actions[bot]"}}]
        if route == f"{api}/pulls/12/merge":
            self.assertEqual(args, ("--method", "PUT", "-f", f"sha={self.head}", "-f", "merge_method=merge"))
            self.mutated = True
            return {"merged": True, "sha": self.merged_sha}
        if route == f"{api}/commits/{self.merged_sha}":
            return {"parents": [{"sha": self.base}, {"sha": self.head}]}
        if route == f"{api}/compare/{self.merged_sha}...main":
            return {"status": "identical"}
        for path, raw in ((merge.STATE, self.target_raw), (merge.PROJECTION, self.projection)):
            if route == f"{api}/contents/{path}?ref={self.merged_sha}":
                return {"content": b64encode(raw).decode(), "encoding": "base64"}
        raise AssertionError(f"Unexpected remote operation: {route}")

    def consume(self, execute=False):
        return merge.consume(self.workspace.repo, 12, 15, self.grant, self.review, execute=execute, api=self.request)

    def test_positive_uses_exact_candidate_and_reads_back_both_state_files(self):
        self.assertEqual(self.consume()["status"], "PREFLIGHT_PASS")
        self.assertFalse(self.mutated)
        self.assertEqual(self.consume(execute=True)["status"], "MERGED_VERIFIED")
        self.assertTrue(self.mutated)

    def test_withdrawn_mandate_or_old_workflow_proof_blocks_before_mutation(self):
        self.active = "0"*64
        with self.assertRaisesRegex(ValueError, "current trusted register"):
            self.consume(execute=True)
        self.active = self.grant_sha
        self.status_proof = "delegated old"
        with self.assertRaisesRegex(ValueError, "same mandate and review"):
            self.consume(execute=True)
        self.assertFalse(self.mutated)

    def test_a_successful_run_for_another_dispatch_target_is_not_reusable(self):
        self.run_title = f"E1 Trusted Regression {self.base}"
        with self.assertRaisesRegex(ValueError, "successful protected-main"):
            self.consume(execute=True)
        self.assertFalse(self.mutated)

    def test_dirty_verifier_checkout_cannot_consume_an_approval(self):
        self.workspace.write(CONFIG, b"dirty")
        with self.assertRaisesRegex(ValueError, "checkout must be clean"):
            self.consume(execute=True)
        self.assertFalse(self.mutated)

    def test_runtime_or_protected_anchor_change_cannot_be_in_same_pr(self):
        w = self.workspace
        self.create_candidate(additional=(CONFIG, b"{}"))
        with self.assertRaisesRegex(ValueError, "may change only state"):
            assemble(w.repo, self.head, self.base, w.home / "outside-scope", delegation_grant_raw=self.grant,
                     delegation_grant_sha256=self.grant_sha, delegation_review_raw=self.review)
