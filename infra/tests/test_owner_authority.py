"""Synthetic controls for the user-owner authority, cutover and authorization expiry.

These fixtures never advance formal STATE; they exercise the validators only.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

from infra.state_validation import (
    BOOTSTRAP_PROJECTION, OWNER, RESTORED_FIELD_SHA256, W4_ROUTE_B,
    validate_projection, validate_projection_binding, validate_state,
)

from infra.tests.test_release_gate import acceptance_fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_gate  # noqa: E402

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures/bootstrap"
NOW = datetime(2030, 1, 2, tzinfo=timezone.utc)
ISSUED, EXPIRES = "2030-01-01T00:00:00Z", "2030-01-03T00:00:00Z"
CANDIDATE = "0123456789abcdef0123456789abcdef01234567"


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf8")


def digest(raw):
    return sha256(raw).hexdigest()


def proof(label):
    return digest(("synthetic owner control: " + label).encode("utf8"))


def owner_projection(state_raw, state, base_raw):
    projection = deepcopy(BOOTSTRAP_PROJECTION)
    projection.update({"authority": OWNER, "formal_publisher": "GITHUB_MAIN", "formal_cutover_authorized": True,
                       "state_revision": state["state_revision"], "decision_id": state["decisions"][-1]["decision_id"],
                       "projected_state_sha256": digest(state_raw), "source_state_sha256": digest(state_raw),
                       "source_master_sha256": digest(base_raw)})
    return projection


class OwnerAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.base_raw = (FIXTURE_ROOT / "state.json").read_bytes()
        self.base = json.loads(self.base_raw)

    def cutover_state(self, base=None):
        base = self.base if base is None else base
        state = deepcopy(base)
        state["state_revision"] += 1
        state["commander_session"] = OWNER + "：用户直接负责（合成测试）"
        state["decisions"].append({"decision_id": f'D{len(state["decisions"]) + 1:03d}', "authority": "USER_OWNER",
                                   "decision": "Synthetic cutover control", "affected_tasks": [],
                                   "source": "private/cutover/user_instruction.json"})
        return state

    def options(self, state, base_raw, *, projection=None, base_projection_raw=None, **auth_updates):
        state_raw = encode(state)
        projection = projection or owner_projection(state_raw, state, base_raw)
        projection_raw = encode(projection)
        authorization = {
            "schema": "E1_STATE_AUTHORIZATION_V2", "status": "STATE_PROJECTION_AUTHORIZED", "authority": OWNER,
            "base_revision": json.loads(base_raw)["state_revision"], "base_state_sha256": digest(base_raw),
            "state_revision": state["state_revision"], "projected_state_sha256": digest(state_raw),
            "projection_sha256": digest(projection_raw), "decision_id": projection["decision_id"], "transitions": [],
            "issued_at": ISSUED, "expires_at": EXPIRES, "cutover": base_projection_raw is None,
            "user_instruction": "合成测试：用户指示切换为用户所有者", "candidate_sha": CANDIDATE,
        }
        authorization.update(auth_updates)
        for key in [k for k, v in auth_updates.items() if v is None]:
            del authorization[key]
        raw = encode(authorization)
        return state_raw, projection_raw, {"trusted_state_raw": base_raw, "trusted_projection_raw": base_projection_raw,
                                           "authorization_raw": raw, "authorization_sha256": digest(raw), "now": NOW,
                                           "candidate_sha": CANDIDATE}

    def check(self, state, base_raw=None, **kwargs):
        state_raw, projection_raw, options = self.options(state, base_raw or self.base_raw, **kwargs)
        return validate_projection(state_raw, projection_raw, **options)

    def test_authorized_cutover_to_user_owner_passes(self):
        result = self.check(self.cutover_state())
        self.assertTrue(result["changed"])
        self.assertEqual(result["state_revision"], self.base["state_revision"] + 1)

    def test_cutover_requires_owner_v2_authorization(self):
        for updates in ({"schema": "E1_STATE_AUTHORIZATION_V1"}, {"authority": "CTRL-E1-003"},
                        {"cutover": False}, {"user_instruction": " "}, {"issued_at": None}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.check(self.cutover_state(), **updates)

    def test_owner_authorization_binds_the_exact_candidate_commit(self):
        state = self.cutover_state()
        for updates in ({"candidate_sha": None}, {"candidate_sha": "f" * 40}, {"candidate_sha": CANDIDATE[:12]},
                        {"candidate_sha": CANDIDATE.upper()}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.check(state, **updates)
        state_raw, projection_raw, options = self.options(state, self.base_raw)
        for other in (None, "f" * 40, CANDIDATE[:12]):
            with self.subTest(caller=other), self.assertRaisesRegex(ValueError, "exact candidate commit"):
                validate_projection(state_raw, projection_raw, **{**options, "candidate_sha": other})

    def test_expired_future_and_overlong_authorizations_rejected(self):
        for updates, message in (({"expires_at": "2030-01-01T12:00:00Z"}, "expired"),
                                 ({"issued_at": "2030-01-02T06:00:00Z"}, "not yet valid"),
                                 ({"expires_at": "2030-02-01T00:00:00Z"}, "validity window"),
                                 ({"expires_at": "2030-01-03"}, "UTC seconds")):
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, message):
                self.check(self.cutover_state(), **updates)

    def test_owner_projection_must_chain_to_base_state(self):
        state = self.cutover_state()
        state_raw = encode(state)
        for key in ("source_master_sha256", "source_state_sha256"):
            projection = owner_projection(state_raw, state, self.base_raw)
            projection[key] = proof(key)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "chain to the trusted base"):
                self.check(state, projection=projection)

    def test_candidate_cannot_self_authorize_cutover(self):
        state = self.cutover_state()
        state_raw, projection_raw, _ = self.options(state, self.base_raw)
        self.assertEqual(validate_projection_binding(state_raw, projection_raw)["scope"], "PROJECTION_BINDING")
        with self.assertRaisesRegex(ValueError, "Missing independently registered"):
            validate_projection(state_raw, projection_raw, trusted_state_raw=self.base_raw, now=NOW)

    def test_owner_cannot_revert_to_commander(self):
        first = self.cutover_state()
        first_raw, first_projection_raw, _ = self.options(first, self.base_raw)
        second = deepcopy(first)
        second["state_revision"] += 1
        second["commander_session"] = self.base["commander_session"]
        second_raw = encode(second)
        projection = deepcopy(BOOTSTRAP_PROJECTION)
        projection.update({"state_revision": second["state_revision"], "decision_id": second["decisions"][-1]["decision_id"],
                           "projected_state_sha256": digest(second_raw), "source_master_sha256": proof("m"),
                           "source_state_sha256": proof("s")})
        with self.assertRaisesRegex(ValueError, "only move from the commander"):
            self.check(second, base_raw=first_raw, projection=projection, base_projection_raw=first_projection_raw)

    def test_owner_continuation_requires_non_cutover_owner_authorization(self):
        first = self.cutover_state()
        first_raw, first_projection_raw, _ = self.options(first, self.base_raw)
        second = deepcopy(first)
        second["state_revision"] += 1
        next(t for t in second["tasks"] if t["task_id"] == "W3")["next_action"] = "Synthetic owner checkpoint"
        result = self.check(second, base_raw=first_raw, base_projection_raw=first_projection_raw)
        self.assertEqual(result["base_revision"], first["state_revision"])
        for updates in ({"cutover": True}, {"schema": "E1_STATE_AUTHORIZATION_V1"}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.check(second, base_raw=first_raw, base_projection_raw=first_projection_raw, **updates)

    def route_b_registration(self):
        owner = self.cutover_state()
        owner_raw, owner_projection_raw, _ = self.options(owner, self.base_raw)
        registration = deepcopy(owner)
        registration["state_revision"] += 1
        approval = {**W4_ROUTE_B, "approval_ref": "private/W4/owner-contract-approval.json",
                    "approval_sha256": proof("contract approval")}
        decision = f'D{len(registration["decisions"]) + 1:03d}'
        registration["decisions"].append({"decision_id": decision, "authority": "USER_OWNER",
                                          "decision": "Synthetic W4 route B contract adoption", "affected_tasks": ["W4"],
                                          "source": approval["approval_ref"]})
        w4 = next(t for t in registration["tasks"] if t["task_id"] == "W4")
        w4["depends_on"] = ["C2"]
        w4["metadata"] = {"route_b": {**W4_ROUTE_B, "approval_decision": decision,
                                      "approval_sha256": approval["approval_sha256"]}}
        return registration, owner_raw, owner_projection_raw, approval

    def test_route_b_registration_requires_exact_owner_approval_and_keeps_w4_queued(self):
        state, base_raw, base_projection, approval = self.route_b_registration()
        self.assertTrue(self.check(state, base_raw, base_projection_raw=base_projection, w4_dependency=approval)["changed"])
        for changed in (None, {**approval, "contract_sha256": proof("wrong contract")},
                        {**approval, "d1_sha256": proof("wrong D1")},
                        {**approval, "approval_ref": W4_ROUTE_B["d1_ref"]},
                        {**approval, "approval_ref": W4_ROUTE_B["contract_ref"]},
                        {**approval, "approval_sha256": W4_ROUTE_B["contract_sha256"]},
                        {**approval, "approval_sha256": W4_ROUTE_B["d1_sha256"]}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.check(state, base_raw, base_projection_raw=base_projection, w4_dependency=changed)
        for task_id, changes in (("W4", {"status": "READY"}), ("M1", {"depends_on": ["C2"]}),
                                 ("W3", {"status": "ACCEPTED", "accepted_submission": "fake/W3.json"})):
            candidate = deepcopy(state)
            next(t for t in candidate["tasks"] if t["task_id"] == task_id).update(changes)
            if task_id == "W3":
                candidate["next_tasks"].remove("W3")
            with self.subTest(task=task_id), self.assertRaisesRegex(ValueError, "dependency (registration|contract changed)"):
                self.check(candidate, base_raw, base_projection_raw=base_projection, w4_dependency=approval)
        for candidate in ({**state, "current_phase": "unrelated formal change"}, {**state, "next_tasks": []}):
            with self.subTest(candidate=candidate["next_tasks"]), self.assertRaisesRegex(ValueError, "cannot mix another disposition"):
                self.check(candidate, base_raw, base_projection_raw=base_projection, w4_dependency=approval)

    def test_route_b_readiness_requires_separate_decision_and_bound_evidence(self):
        registration, owner_raw, owner_projection, approval = self.route_b_registration()
        registration_raw, registration_projection, options = self.options(
            registration, owner_raw, base_projection_raw=owner_projection, w4_dependency=approval)
        self.assertTrue(validate_projection(registration_raw, registration_projection, **options)["changed"])
        state = deepcopy(registration)
        state["state_revision"] += 1
        w4 = next(t for t in state["tasks"] if t["task_id"] == "W4")
        w4["status"] = "READY"
        decision = f'D{len(state["decisions"]) + 1:03d}'
        record_ref = "private/W4/readiness.json"
        state["decisions"].append({"decision_id": decision, "authority": "USER_OWNER", "decision": "Synthetic W4 readiness",
                                   "affected_tasks": ["W4"], "source": record_ref})
        transition = {"task_id": "W4", "from": "QUEUED", "to": "READY", "decision_id": decision,
                      "record_ref": record_ref, "record_sha256": proof("readiness")}
        readiness = {"contract_sha256": W4_ROUTE_B["contract_sha256"], "readiness_record_sha256": proof("readiness"),
                     "coverage_and_budget_sha256": proof("budget"), "pilot_and_control_sha256": proof("control"),
                     "independent_facts_sha256": proof("facts"), "reviewer_reliability_sha256": proof("reliability"),
                     "owner_resource_approval_sha256": proof("resource approval"),
                     "blind_review_sha256": [proof("first"), proof("second")]}
        args = {"base_projection_raw": registration_projection, "transitions": [transition]}
        self.assertTrue(self.check(state, registration_raw, **args, w4_readiness=readiness)["changed"])
        for changed in (None, {**readiness, "contract_sha256": proof("unapproved")},
                        {k: v for k, v in readiness.items() if k != "reviewer_reliability_sha256"},
                        {**readiness, "owner_resource_approval_sha256": None},
                        {**readiness, "blind_review_sha256": [proof("first")] * 2},
                        {**readiness, "readiness_record_sha256": proof("wrong readiness")}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.check(state, registration_raw, **args, w4_readiness=changed)
        del w4["metadata"]
        with self.assertRaisesRegex(ValueError, "route approval changed"):
            self.check(state, registration_raw, **args, w4_readiness=readiness)

    def test_owner_disposition_requires_user_owner_decision(self):
        first = self.cutover_state()
        first_raw, first_projection_raw, _ = self.options(first, self.base_raw)
        for authority, ok in (("USER_OWNER", True), ("COMMAND", False)):
            state = deepcopy(first)
            state["state_revision"] += 1
            decision_id = f'D{len(state["decisions"]) + 1:03d}'
            state["decisions"].append({"decision_id": decision_id, "authority": authority, "decision": "Synthetic W3 revision",
                                       "affected_tasks": ["W3"], "source": "private/W3/owner_revision.json"})
            w3 = next(t for t in state["tasks"] if t["task_id"] == "W3")
            steps = [{"task_id": "W3", "from": w3["status"], "to": "WORKING", "decision_id": decision_id,
                      "record_ref": "private/W3/working.json", "record_sha256": proof("w")},
                     {"task_id": "W3", "from": "WORKING", "to": "SUBMITTED", "decision_id": decision_id,
                      "record_ref": "private/W3/submitted.json", "record_sha256": proof("s")},
                     {"task_id": "W3", "from": "SUBMITTED", "to": "REVISION", "decision_id": decision_id,
                      "record_ref": "private/W3/owner_revision.json", "record_sha256": proof("r")}]
            with self.subTest(authority=authority):
                call = lambda: self.check(state, base_raw=first_raw, base_projection_raw=first_projection_raw, transitions=steps)
                if ok:
                    self.assertTrue(call()["changed"])
                else:
                    with self.assertRaisesRegex(ValueError, "lacks a commander decision"):
                        call()

    def test_restored_task_fields_allowed_unknown_fields_rejected(self):
        state = deepcopy(self.base)
        w3 = next(t for t in state["tasks"] if t["task_id"] == "W3")
        w3.update(execution_window="W3-CODEX-01", execution_base_revision=24)
        validate_state(state)
        w3["not_in_mapping"] = 1
        with self.assertRaisesRegex(ValueError, "Unknown required schema fields"):
            validate_state(state)

    def test_restored_fields_accept_only_reviewed_historical_values(self):
        self.assertEqual(sum(len(v) for v in RESTORED_FIELD_SHA256.values()), 36)
        withheld = {"withheld": "BLIND_OR_PRIVATE_STRUCTURED_DATA", "asset_ref": "asset:E1-REV24-MAIN#03_STATE.json",
                    "json_pointer": "/tasks/5/review_dispatch", "sha256": proof("dispatch")}
        cases = [("W3", "execution_base_revision", 24.0), ("W3", "execution_base_revision", True),
                 ("W3", "execution_window", "W3-CODEX-01 "), ("W3", "review_dispatch", withheld),
                 ("W3", "review_dispatch", {"reviewer": "05", "package_id": "R-" + "0123456789ABCDEF"}),
                 ("W3", "professional_review", {"reviewer": "05", "anonymous_id": {"prefix": "R-", "hex": "0123456789ABCDEF"}}),
                 ("W3", "professional_review", {"reviewer": "05", "responses": [{"question": 1, "answer": "SYNTHETIC"}]}),
                 ("W2", "independent_review", {"A_url": "Drive" + ".Google.Com/file/d/SYNTHETIC/view"}),
                 ("W2", "independent_review", {"A_url": "/mnt/private/reviews/05/SYNTHETIC.json"}),
                 ("W2", "independent_review", {"A_url": "C:\\private\\reviews\\05\\SYNTHETIC.json"}),
                 ("W1", "review_dispatch", "W3-CODEX-01")]
        for task_id, key, value in cases:
            state = deepcopy(self.base)
            next(t for t in state["tasks"] if t["task_id"] == task_id)[key] = value
            with self.subTest(task=task_id, key=key, value=value), self.assertRaises(ValueError):
                validate_state(state)

    def test_projection_cutover_flag_must_be_strict_boolean(self):
        state_raw = self.base_raw
        for value in (0, 0.0, None, "false"):
            legacy = json.loads((FIXTURE_ROOT / "projection.json").read_bytes())
            legacy["formal_cutover_authorized"] = value
            with self.subTest(legacy=value), self.assertRaisesRegex(ValueError, "cutover requires separate"):
                validate_projection_binding(state_raw, encode(legacy))
        state = self.cutover_state()
        raw = encode(state)
        for value in (1, 1.0, "true"):
            projection = owner_projection(raw, state, self.base_raw)
            projection["formal_cutover_authorized"] = value
            with self.subTest(owner=value), self.assertRaisesRegex(ValueError, "cutover requires separate"):
                validate_projection_binding(raw, encode(projection))

    def test_commander_must_match_projection_authority(self):
        state = self.cutover_state()
        state_raw = encode(state)
        legacy = deepcopy(BOOTSTRAP_PROJECTION)
        legacy.update({"state_revision": state["state_revision"], "decision_id": state["decisions"][-1]["decision_id"],
                       "projected_state_sha256": digest(state_raw)})
        with self.assertRaisesRegex(ValueError, "does not match projection authority"):
            validate_projection_binding(state_raw, encode(legacy))
        mixed = owner_projection(state_raw, state, self.base_raw)
        mixed["formal_publisher"] = "DRIVE_CTRL-E1-003"
        with self.assertRaisesRegex(ValueError, "cutover requires separate authorization"):
            validate_projection_binding(state_raw, encode(mixed))


class OwnerReleaseGateTests(unittest.TestCase):
    def setUp(self):
        sha = "a" * 40
        self.state = {"state_revision": 26, "semantic_version": "0.2.0",
                      "tasks": [{"task_id": k, "status": "ACCEPTED"} for k in ("W3", "W4", "M1", "R1")]}
        matrix = acceptance_fixture()
        receipt = {"state_revision": 26, "release_tag": "e1-v0.1.0",
                   "professional_acceptance_sha256": matrix["deliveries"]["G5"]["receipt_sha256"],
                   "verified_results_sha256": "c" * 64, "issue12_acceptance": matrix}
        receipt_raw = json.dumps(receipt, sort_keys=True).encode("utf8")
        self.record = {"authority": OWNER, "status": "FORMAL_RELEASE_AUTHORIZED", "decision_id": "SYNTHETIC_TEST_ONLY",
                       "commit_sha": sha, "semantic_version": "0.2.0", **receipt,
                       "release_bundle_manifest_sha256": digest(receipt_raw), "issued_at": ISSUED, "expires_at": EXPIRES,
                       "user_instruction": "合成测试：用户指示发布 e1-v0.1.0"}
        self.arguments = dict(tag="e1-v0.1.0", sha=sha, ref="refs/heads/main", state=self.state,
                              receipt_raw=receipt_raw, tracked_files=matrix["function_files"], authority=OWNER, now=NOW)

    def run_gate(self, record, **overrides):
        raw = json.dumps(record, sort_keys=True).encode("utf8")
        return release_gate.validate_authorization(**{**self.arguments, "raw": raw, "anchor": digest(raw), **overrides})

    def test_owner_release_authorization_within_validity_passes(self):
        self.assertEqual(self.run_gate(self.record)["authority"], OWNER)

    def test_owner_release_rejects_expired_missing_window_or_wrong_authority(self):
        for change in ({"expires_at": "2030-01-01T06:00:00Z"}, {"issued_at": "2030-01-02T06:00:00Z"},
                       {"authority": "CTRL-E1-003"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_gate({**self.record, **change})
        for field in ("expires_at", "issued_at", "user_instruction"):
            record = dict(self.record)
            del record[field]
            with self.subTest(missing=field), self.assertRaises(ValueError):
                self.run_gate(record)
        with self.assertRaisesRegex(ValueError, "quote the user instruction"):
            self.run_gate({**self.record, "user_instruction": " "})
        with self.assertRaisesRegex(ValueError, "No GitHub publishing authority"):
            self.run_gate(self.record, authority="SOMEONE")


if __name__ == "__main__":
    unittest.main()
