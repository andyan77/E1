"""Exercise exact Git-object assembly, trust boundaries and deletion behavior."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from infra.state_validation import OWNER, W4_ROUTE_B
from infra.trusted_workspace import assemble, load_registry, relative_path


FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures/bootstrap"


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf8")


class TrustedWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.run_git("init", "-q")
        self.run_git("config", "user.name", "E1 Verification")
        self.run_git("config", "user.email", "verification@invalid.local")
        contract = b"S03: Preserve the independently expected runtime behavior.\n"
        self.modules = [{
            "module_id": "CORE", "status": "IMPLEMENTED", "entrypoint": "modules/core/main.py",
            "source_paths": ["modules/core"], "depends_on": [],
            "contract_refs": [{"path": "contract.md", "sha256": sha256(contract).hexdigest(), "clauses": ["S03"]}],
            "verification": {"entrypoint": "infra/checks/core.py", "required_assertions": ["CORE.S03"], "timeout_seconds": 15},
        }, {
            "module_id": "FUTURE", "status": "QUEUED", "entrypoint": "modules/future/main.py",
            "source_paths": ["modules/future"], "depends_on": ["CORE"], "contract_refs": [], "verification": None,
        }]
        self.write("infra/modules.json", encode(self.modules))
        self.write("contract.md", contract)
        self.write("infra/checks/core.py", b"# Independent expected result, controlled by the verifier.\nEXPECTED = 'trusted'\n")
        self.write("tests/frozen.py", b"assert 1 == 1\n")
        self.write("modules/core/main.py", b"from pathlib import Path\nprint(Path(__file__).with_name('value.txt').read_text())\n")
        self.write("modules/core/value.txt", b"trusted")
        self.write("modules/core/old_helper.py", b"VALUE = 'old'\n")
        self.write("03_STATE.json", (FIXTURE_ROOT / "state.json").read_bytes())
        self.write("infra/state_projection.json", (FIXTURE_ROOT / "projection.json").read_bytes())
        self.base = self.commit("Approved fixture baseline")

    def run_git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], stderr=subprocess.PIPE)

    def write(self, name, raw):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def commit(self, message):
        self.run_git("add", "--all")
        self.run_git("commit", "--quiet", "--allow-empty", "-m", message)
        return self.run_git("rev-parse", "HEAD").decode().strip()

    def build(self, sha=None, **kwargs):
        return assemble(self.repo, sha or self.commit("Candidate fixture"), self.base,
                        self.home / "assembled", **kwargs)

    def test_complete_snapshot_includes_new_code_resources_and_deletions(self):
        (self.repo / "modules/core/old_helper.py").unlink()
        (self.repo / "modules/core/value.txt").unlink()
        self.write("modules/core/main.py", b"from new_helper import value\nprint(value())\n")
        self.write("modules/core/new_helper.py", b"from pathlib import Path\ndef value():\n    return (Path(__file__).parent / 'data/new.json').read_text()\n")
        self.write("modules/core/data/new.json", b'{"source":"candidate"}')
        candidate = self.commit("New dependency and resource; remove obsolete files")
        binding = self.build(candidate)
        root = self.home / "assembled"
        result = subprocess.run([sys.executable, "-B", str(root / "modules/core/main.py")],
                                capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout), {"source": "candidate"})
        self.assertFalse((root / "modules/core/old_helper.py").exists())
        self.assertFalse((root / "modules/core/value.txt").exists())
        inventory = {row["path"]: row for row in binding["modules"][0]["source_inventory"]}
        self.assertEqual(set(inventory), {"modules/core/main.py", "modules/core/new_helper.py", "modules/core/data/new.json"})
        self.assertEqual(inventory["modules/core/data/new.json"]["sha256"], sha256(b'{"source":"candidate"}').hexdigest())
        self.assertEqual((binding["candidate_sha"], binding["verifier_sha"]), (candidate, self.base))
        self.assertEqual(binding["verifier_source"], "LOCAL_REVIEW")

    def test_route_b_assembly_binds_owner_approval_and_original_public_bytes(self):
        state = json.loads((FIXTURE_ROOT / "state.json").read_bytes())
        projection = json.loads((FIXTURE_ROOT / "projection.json").read_bytes())
        state["commander_session"] = OWNER
        base_raw = encode(state)
        base_hash = sha256(base_raw).hexdigest()
        projection.update(authority=OWNER, formal_publisher="GITHUB_MAIN", formal_cutover_authorized=True,
                          projected_state_sha256=base_hash, source_state_sha256=base_hash)
        self.write("03_STATE.json", base_raw)
        self.write("infra/state_projection.json", encode(projection))
        for key in ("contract_ref", "d1_ref"):
            path = W4_ROUTE_B[key]
            self.write(path, (Path(__file__).resolve().parents[2] / path).read_bytes())
        self.base = self.commit("Synthetic admitted owner baseline with frozen public records")

        state["state_revision"] += 1
        decision = f'D{len(state["decisions"]) + 1:03d}'
        approval_path = "private/W4/approval.json"
        approval_hash = sha256(b"synthetic additional approval").hexdigest()
        state["decisions"].append({"decision_id": decision, "authority": "USER_OWNER", "affected_tasks": ["W4"],
                                   "decision": "Synthetic separate approval of v0.2", "source": approval_path})
        w4 = next(task for task in state["tasks"] if task["task_id"] == "W4")
        w4["depends_on"] = ["C2"]
        w4["metadata"] = {"route_b": {**W4_ROUTE_B, "approval_decision": decision, "approval_sha256": approval_hash}}
        candidate_state = encode(state)
        state_hash = sha256(candidate_state).hexdigest()
        projection.update(decision_id=decision, state_revision=state["state_revision"], source_master_sha256=base_hash,
                          source_state_sha256=state_hash, projected_state_sha256=state_hash)
        candidate_projection = encode(projection)
        self.write("03_STATE.json", candidate_state)
        self.write("infra/state_projection.json", candidate_projection)
        this_minute = datetime.now(timezone.utc)
        authorization = {
            "schema": "E1_STATE_AUTHORIZATION_V2", "status": "STATE_PROJECTION_AUTHORIZED", "authority": OWNER,
            "base_revision": state["state_revision"] - 1, "base_state_sha256": base_hash,
            "state_revision": state["state_revision"], "projected_state_sha256": state_hash,
            "projection_sha256": sha256(candidate_projection).hexdigest(), "decision_id": decision, "transitions": [],
            "cutover": False, "user_instruction": "Synthetic test only: approve this exact separate registration",
            "issued_at": (this_minute - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expires_at": (this_minute + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "w4_dependency": {**W4_ROUTE_B, "approval_ref": approval_path, "approval_sha256": approval_hash},
        }

        def candidate_authorization(candidate):
            raw = encode({**authorization, "candidate_sha": candidate})
            return {"authorization_raw": raw, "authorization_sha256": sha256(raw).hexdigest()}

        good = self.commit("Synthetic exact W4 dependency registration")
        report = self.build(good, **candidate_authorization(good))
        self.assertTrue(report["state_verification"]["changed"])
        accepted = json.loads((self.home / "assembled/03_STATE.json").read_bytes())
        queued = next(task for task in accepted["tasks"] if task["task_id"] == "W4")
        self.assertEqual((queued["status"], queued["depends_on"]), ("QUEUED", ["C2"]))
        self.write(W4_ROUTE_B["contract_ref"], b"Not the original route B contract")
        bad = self.commit("Tampered route B contract under fresh synthetic authorization")
        with self.assertRaisesRegex(ValueError, "evidence differs from the trusted version"):
            assemble(self.repo, bad, self.base, self.home / "rejected", **candidate_authorization(bad))

    def test_removed_resource_is_not_restored_from_trusted_baseline(self):
        (self.repo / "modules/core/value.txt").unlink()
        self.build()
        result = subprocess.run([sys.executable, "-B", str(self.home / "assembled/modules/core/main.py")],
                                capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"FileNotFoundError", result.stderr)

    def test_candidate_status_cannot_disable_existing_module(self):
        self.modules[0]["status"] = "QUEUED"
        self.write("infra/modules.json", encode(self.modules))
        binding = self.build()
        self.assertEqual(binding["required_modules"], ["CORE"])
        self.assertTrue(binding["modules"][0]["required"])
        self.assertEqual(binding["modules"][0]["candidate_status"], "QUEUED")
        self.assertEqual(json.loads((self.home / "assembled/infra/modules.json").read_bytes())[0]["status"], "IMPLEMENTED")

    def test_entire_module_removal_and_queued_status_cannot_skip_verification(self):
        shutil.rmtree(self.repo / "modules/core")
        self.modules[0]["status"] = "QUEUED"
        self.write("infra/modules.json", encode(self.modules))
        with self.assertRaisesRegex(ValueError, "missing a required runtime path"):
            self.build()

    def test_missing_entrypoint_cannot_reuse_baseline_entrypoint(self):
        (self.repo / "modules/core/main.py").unlink()
        with self.assertRaisesRegex(ValueError, "missing its runtime entrypoint"):
            self.build()

    def test_queued_module_with_candidate_runtime_requires_approved_verification(self):
        self.write("modules/future/main.py", b"print('success')\n")
        with self.assertRaisesRegex(ValueError, "no approved verification contract"):
            self.build()

    def test_new_runtime_requires_verification_even_if_both_registries_say_queued(self):
        self.modules[0]["status"] = "QUEUED"
        self.write("infra/modules.json", encode(self.modules))
        shutil.rmtree(self.repo / "modules/core")
        self.base = self.commit("Approved registration before implementation")
        self.write("modules/core/main.py", b"print('candidate implementation')\n")
        binding = self.build()
        self.assertEqual(binding["required_modules"], ["CORE"])

    def test_candidate_cannot_change_runtime_and_trust_scope_together(self):
        self.write("modules/core/value.txt", b"changed runtime resource")
        for field, value in (("source_paths", ["modules/core", "other_runtime"]),
                             ("verification", {"entrypoint": "infra/checks/core.py", "required_assertions": ["SELF_PASS"], "timeout_seconds": 15})):
            with self.subTest(field=field):
                changed = deepcopy(self.modules)
                changed[0][field] = value
                self.write("infra/modules.json", encode(changed))
                with self.assertRaisesRegex(ValueError, "reviewed separately"):
                    self.build()

    def test_control_only_registration_uses_old_trusted_scope_until_approved(self):
        self.modules[1]["contract_refs"] = deepcopy(self.modules[0]["contract_refs"])
        self.modules[1]["verification"] = {"entrypoint": "infra/checks/future.py",
                                            "required_assertions": ["FUTURE.S03"], "timeout_seconds": 15}
        self.write("infra/checks/future.py", b"raise RuntimeError('unapproved proposal must not run')\n")
        self.write("infra/modules.json", encode(self.modules))
        binding = self.build()
        root = self.home / "assembled"
        self.assertEqual(binding["required_modules"], ["CORE"])
        self.assertIn("FUTURE.verification", binding["proposed_control_changes"])
        self.assertFalse((root / "infra/checks/future.py").exists())
        self.assertIsNone(json.loads((root / "infra/modules.json").read_bytes())[1]["verification"])

    def test_registration_then_implementation_has_no_trust_bootstrap_deadlock(self):
        self.modules[1]["contract_refs"] = deepcopy(self.modules[0]["contract_refs"])
        self.modules[1]["verification"] = {"entrypoint": "infra/checks/future.py",
                                            "required_assertions": ["FUTURE.S03"], "timeout_seconds": 15}
        self.write("infra/checks/future.py", b"EXPECTED = 'frozen future behavior'\n")
        self.write("infra/modules.json", encode(self.modules))
        registration = self.commit("Control-only registration proposal")
        self.assertEqual(self.build(registration)["required_modules"], ["CORE"])
        # Independent approval promotes that exact control commit to the next
        # verifier baseline. A later implementation is checked with its suite.
        self.write("modules/future/main.py", b"print('new implementation')\n")
        candidate = self.commit("Implementation after control approval")
        binding = assemble(self.repo, candidate, registration, self.home / "after-approval")
        self.assertEqual(binding["required_modules"], ["CORE", "FUTURE"])
        self.assertFalse(binding["proposed_control_changes"])

    def test_new_source_scope_cannot_hide_runtime_in_control_only_proposal(self):
        self.modules[0]["source_paths"].append("other_runtime")
        self.write("infra/modules.json", encode(self.modules))
        self.write("other_runtime/resource.json", b'{"implementation":"not yet registered"}')
        with self.assertRaisesRegex(ValueError, "New trust scope already contains candidate runtime"):
            self.build()

    def test_control_only_new_module_registration_does_not_select_it(self):
        self.modules.append({"module_id": "NEXT", "status": "QUEUED", "entrypoint": "modules/next/main.py",
                             "source_paths": ["modules/next"], "depends_on": ["CORE"],
                             "contract_refs": [], "verification": None})
        self.write("infra/modules.json", encode(self.modules))
        binding = self.build()
        self.assertEqual(binding["required_modules"], ["CORE"])
        self.assertIn("NEXT.source_paths", binding["proposed_control_changes"])
        self.assertNotIn("NEXT", [m["module_id"] for m in binding["modules"]])

    def test_candidate_test_and_runner_changes_leave_frozen_verifier_intact(self):
        self.write("infra/checks/core.py", b"EXPECTED = 'candidate self-certified'\n")
        self.write("tests/frozen.py", b"raise RuntimeError('candidate test must not run')\n")
        self.write("infra/new_checker.py", b"print('unapproved new verifier')\n")
        binding = self.build()
        root = self.home / "assembled"
        self.assertIn("EXPECTED = 'trusted'", (root / "infra/checks/core.py").read_text())
        self.assertEqual((root / "tests/frozen.py").read_bytes(), b"assert 1 == 1\n")
        self.assertFalse((root / "infra/new_checker.py").exists())
        self.assertEqual(set(binding["ignored_control_changes"]), {"infra/checks/core.py", "tests/frozen.py", "infra/new_checker.py"})

    def test_candidate_cannot_modify_frozen_contract(self):
        self.write("contract.md", b"Anything is now accepted.\n")
        with self.assertRaisesRegex(ValueError, "changes frozen contract"):
            self.build()

    def test_candidate_cannot_supply_missing_trusted_checker(self):
        (self.repo / "infra/checks/core.py").unlink()
        self.base = self.commit("Baseline fixture lacking verifier")
        self.write("infra/checks/core.py", b"print('self approved')\n")
        with self.assertRaisesRegex(ValueError, "no trusted verification entrypoint"):
            self.build()

    def test_missing_registered_runtime_dependency_file_is_rejected(self):
        self.modules[0]["source_paths"].append("dependency.lock")
        self.write("dependency.lock", b"runtime dependency fixture\n")
        self.write("infra/modules.json", encode(self.modules))
        self.base = self.commit("Approved dependency registration")
        (self.repo / "dependency.lock").unlink()
        with self.assertRaisesRegex(ValueError, "missing a required runtime path"):
            self.build()

    def test_registered_but_unavailable_module_dependency_is_rejected(self):
        self.modules[1]["depends_on"] = []
        self.modules[0]["depends_on"] = ["FUTURE"]
        self.write("infra/modules.json", encode(self.modules))
        self.base = self.commit("Dependency is registered but has no runtime")
        with self.assertRaisesRegex(ValueError, "unavailable runtime dependency"):
            self.build()

    def test_unknown_execution_and_dependency_paths_are_rejected(self):
        for name in ("unregistered.py", "requirements.txt"):
            with self.subTest(path=name):
                self.write(name, b"new runtime input\n")
                with self.assertRaisesRegex(ValueError, "Unregistered candidate execution or dependency path"):
                    self.build()
                (self.repo / name).unlink()

    def test_unregistered_data_resource_cannot_silently_use_trusted_bytes(self):
        self.write("deliveries/C2/runtime_config.json", b'{"value":"trusted"}')
        self.base = self.commit("Fixture with an unregistered data resource")
        self.write("deliveries/C2/runtime_config.json", b'{"value":"candidate"}')
        self.write("modules/core/main.py", b"from pathlib import Path\nprint(Path('deliveries/C2/runtime_config.json').read_text())\n")
        with self.assertRaisesRegex(ValueError, "Unregistered candidate runtime resource path"):
            self.build()

    def test_symlink_and_submodule_entries_are_rejected(self):
        os.symlink("/etc/passwd", self.repo / "modules/core/link")
        with self.assertRaisesRegex(ValueError, "Symlinks"):
            self.build()
        (self.repo / "modules/core/link").unlink()
        self.run_git("add", "--all")
        self.run_git("update-index", "--add", "--cacheinfo", "160000", self.base, "modules/core/dependency")
        self.run_git("commit", "-q", "-m", "Submodule fixture")
        sha = self.run_git("rev-parse", "HEAD").decode().strip()
        with self.assertRaisesRegex(ValueError, "submodules"):
            self.build(sha)

    def test_unsafe_paths_and_control_overlap_are_rejected(self):
        for path in ("../escape", "/tmp/escape", "./module", ".", "a/../b", "a\\b", "C:/module"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                relative_path(path)
        rows = deepcopy(self.modules)
        rows[0]["source_paths"] = ["infra"]
        with self.assertRaisesRegex(ValueError, "overlap trusted controls"):
            load_registry(encode(rows))

    def test_approved_source_path_cannot_overlay_frozen_tests(self):
        self.write("modules/core/tests/frozen.py", b"assert False\n")
        self.base = self.commit("Invalid runtime scope includes frozen tests")
        with self.assertRaisesRegex(ValueError, "overlap frozen tests"):
            self.build()

    def test_runtime_tests_are_rejected_before_the_candidate_can_become_a_baseline(self):
        self.write("modules/core/tests/new_case.py", b"assert True\n")
        candidate = self.commit("Candidate test added inside runtime")
        with self.assertRaisesRegex(ValueError, "overlap frozen tests"):
            self.build(candidate)
        # The same invariant applies if an invalid snapshot is supplied as a
        # verifier; it cannot first pass and then poison the next baseline.
        self.base = candidate
        with self.assertRaisesRegex(ValueError, "overlap frozen tests"):
            self.build(candidate)

    def test_duplicate_json_keys_and_new_trust_receipts_are_rejected(self):
        duplicate = encode(self.modules).replace(b'"status": "IMPLEMENTED"', b'"status": "QUEUED", "status": "IMPLEMENTED"')
        with self.assertRaisesRegex(ValueError, "Duplicate registry JSON key"):
            load_registry(duplicate)
        self.write("infra/trusted_binding.json", b'{"required_modules":[]}')
        with self.assertRaisesRegex(ValueError, "must not be supplied by a commit"):
            self.build()

    def test_self_consistent_state_change_needs_independent_authorization(self):
        state = json.loads((self.repo / "03_STATE.json").read_bytes())
        state["state_revision"] += 1
        decision_id = f'D{len(state["decisions"]) + 1:03d}'
        state["decisions"].append({"decision_id": decision_id, "authority": "COMMAND", "decision": "Synthetic next checkpoint", "affected_tasks": ["W3"]})
        raw = encode(state)
        projection = {**json.loads((FIXTURE_ROOT / "projection.json").read_bytes()),
                      "state_revision": state["state_revision"], "decision_id": decision_id,
                      "projected_state_sha256": sha256(raw).hexdigest(),
                      "source_master_sha256": "a" * 64, "source_state_sha256": "b" * 64}
        self.write("03_STATE.json", raw)
        self.write("infra/state_projection.json", encode(projection))
        self.write("infra/candidate_authorization.json", b'{"authority":"CTRL-E1-003"}')
        with self.assertRaisesRegex(ValueError, "Missing independently registered state authorization"):
            self.build()

    def test_local_run_cannot_claim_protected_main_provenance(self):
        with patch.dict(os.environ, {"GITHUB_REF": "refs/heads/candidate", "GITHUB_SHA": self.base}):
            with self.assertRaisesRegex(ValueError, "not this protected-main"):
                self.build(verifier_source="PROTECTED_MAIN")

    def test_state_authorization_is_never_written_into_workspace(self):
        token = b"private authorization fixture do not copy"
        self.build(authorization_raw=token, authorization_sha256=sha256(token).hexdigest())
        self.assertFalse(any(token in p.read_bytes() for p in (self.home / "assembled").rglob("*") if p.is_file()))

    def test_existing_workspace_is_not_reused(self):
        self.build()
        with self.assertRaisesRegex(ValueError, "must be a new directory"):
            self.build()


if __name__ == "__main__":
    unittest.main()
