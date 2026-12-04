"""State gate controls use synthetic advancement; they never advance formal STATE."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from infra.state_validation import (
    BOOTSTRAP_PROJECTION, validate_projection, validate_projection_binding, validate_state,
)


FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures/bootstrap"


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf8")


def digest(value):
    return sha256(value).hexdigest()


def proof(label):
    return digest(("synthetic control: " + label).encode("utf8"))


class StateValidationTests(unittest.TestCase):
    def setUp(self):
        self.base_raw = (FIXTURE_ROOT / "state.json").read_bytes()
        self.base = json.loads(self.base_raw)
        self.projection_raw = (FIXTURE_ROOT / "projection.json").read_bytes()
        self.base_revision = self.base["state_revision"]
        self.last_decision = self.base["decisions"][-1]["decision_id"]
        self.next_decision = self.decision_after(self.base)

    @staticmethod
    def decision_after(state):
        return f'D{len(state["decisions"]) + 1:03d}'

    def candidate(self):
        state = deepcopy(self.base)
        state["state_revision"] += 1
        state["updated_at"] = "2030-01-01T00:00:00+00:00"
        state["decisions"].append({
            "decision_id": self.next_decision, "authority": "COMMAND", "decision": "Synthetic W3 acceptance and W4 dispatch control",
            "source": "private/W3/commander_acceptance.json", "affected_tasks": ["W3", "W4"],
        })
        tasks = {task["task_id"]: task for task in state["tasks"]}
        tasks["W3"]["status"] = "ACCEPTED"
        tasks["W3"]["accepted_submission"] = "private/W3/receipt.json"
        tasks["W4"]["status"] = "READY"
        state["next_tasks"] = ["W4"]
        transitions = [
            self.transition("W3", "REVISION", "WORKING"),
            self.transition("W3", "WORKING", "SUBMITTED"),
            self.transition("W3", "SUBMITTED", "ACCEPTED"),
            self.transition("W4", "QUEUED", "READY"),
        ]
        transitions[2].update({"record_ref": "private/W3/commander_acceptance.json",
                               "submission_ref": "private/W3/receipt.json",
                               "submission_sha256": proof("submission"), "evidence_sha256": proof("verification")})
        return state, transitions

    def transition(self, task_id, start, end):
        return {"task_id": task_id, "from": start, "to": end, "decision_id": self.next_decision,
                "record_ref": f"private/{task_id}/{end.lower()}.json", "record_sha256": proof(task_id + end)}

    def inputs(self, state, transitions, *, base_raw=None, projection_updates=None, authorization_updates=None):
        base_raw = self.base_raw if base_raw is None else base_raw
        state_raw = encode(state)
        projection = deepcopy(BOOTSTRAP_PROJECTION)
        projection.update({"state_revision": state["state_revision"], "decision_id": state["decisions"][-1]["decision_id"],
                           "projected_state_sha256": digest(state_raw), "source_master_sha256": proof("new master"),
                           "source_state_sha256": proof("new private state")})
        projection.update(projection_updates or {})
        projection_raw = encode(projection)
        authorization = {
            "schema": "E1_STATE_AUTHORIZATION_V1", "status": "STATE_PROJECTION_AUTHORIZED", "authority": "CTRL-E1-003",
            "base_revision": json.loads(base_raw)["state_revision"], "base_state_sha256": digest(base_raw),
            "state_revision": state["state_revision"], "projected_state_sha256": digest(state_raw),
            "projection_sha256": digest(projection_raw), "decision_id": projection["decision_id"], "transitions": transitions,
        }
        authorization.update(authorization_updates or {})
        authorization_raw = encode(authorization)
        return state_raw, projection_raw, {"trusted_state_raw": base_raw, "authorization_raw": authorization_raw,
                                           "authorization_sha256": digest(authorization_raw)}

    def validate(self, state, transitions, **kwargs):
        state_raw, projection_raw, options = self.inputs(state, transitions, **kwargs)
        return validate_projection(state_raw, projection_raw, **options)

    def test_unchanged_engineering_commit_keeps_revision(self):
        result = validate_projection(self.base_raw, self.projection_raw)
        self.assertFalse(result["changed"])
        self.assertEqual(result["state_revision"], self.base_revision)

    def test_original_base_without_projection_is_accepted(self):
        result = validate_projection(self.base_raw, self.projection_raw, trusted_state_raw=self.base_raw)
        self.assertEqual(result["status"], "PASS")

    def test_public_binding_does_not_authorize_a_change(self):
        state, transitions = self.candidate()
        state_raw, projection_raw, _ = self.inputs(state, transitions)
        self.assertEqual(validate_projection_binding(state_raw, projection_raw)["scope"], "PROJECTION_BINDING")
        with self.assertRaisesRegex(ValueError, "Missing independently registered"):
            validate_projection(state_raw, projection_raw, trusted_state_raw=self.base_raw)

    def test_valid_recorded_path_accepts_w3_before_releasing_w4(self):
        state, transitions = self.candidate()
        result = self.validate(state, transitions)
        self.assertTrue(result["changed"])
        self.assertEqual(result["state_revision"], self.base_revision + 1)
        self.assertEqual(json.loads(self.base_raw), self.base)
        self.assertEqual(state["evidence_results"], self.base["evidence_results"])

    def test_authorized_next_action_checkpoint_reuses_existing_decision(self):
        state = deepcopy(self.base)
        state["state_revision"] += 1
        next(t for t in state["tasks"] if t["task_id"] == "W3")["next_action"] = "Synthetic checkpoint: continue the authorized revision"
        state_raw, projection_raw, options = self.inputs(state, [])
        result = validate_projection(state_raw, projection_raw, **options)
        self.assertEqual(result["decision_id"], self.last_decision)
        self.assertEqual(result["state_revision"], self.base_revision + 1)
        with self.assertRaisesRegex(ValueError, "Missing independently registered"):
            validate_projection(state_raw, projection_raw, trusted_state_raw=self.base_raw)

    def test_authorized_working_checkpoint_reuses_existing_decision(self):
        state = deepcopy(self.base)
        state["state_revision"] += 1
        next(t for t in state["tasks"] if t["task_id"] == "W3")["status"] = "WORKING"
        step = self.transition("W3", "REVISION", "WORKING")
        step["decision_id"] = self.last_decision
        state_raw, projection_raw, options = self.inputs(state, [step])
        self.assertTrue(validate_projection(state_raw, projection_raw, **options)["changed"])
        with self.assertRaisesRegex(ValueError, "Missing independently registered"):
            validate_projection(state_raw, projection_raw, trusted_state_raw=self.base_raw)

    def test_further_state_uses_approved_projection_without_bootstrap_reset(self):
        first, transitions = self.candidate()
        first_raw, first_projection_raw, first_options = self.inputs(first, transitions)
        self.assertEqual(validate_projection(first_raw, first_projection_raw, **first_options)["state_revision"], self.base_revision + 1)
        second = deepcopy(first)
        second["state_revision"] = first["state_revision"] + 1
        second["decisions"].append({"decision_id": self.decision_after(first), "authority": "COMMAND", "decision": "Start W4",
                                    "affected_tasks": ["W4"], "source": "private/W4/working.json"})
        next(t for t in second["tasks"] if t["task_id"] == "W4")["status"] = "WORKING"
        step = self.transition("W4", "READY", "WORKING")
        step["decision_id"] = self.decision_after(first)
        state_raw, projection_raw, options = self.inputs(second, [step], base_raw=first_raw,
            projection_updates={"source_master_sha256": proof("second master"), "source_state_sha256": proof("second state")})
        options["trusted_projection_raw"] = first_projection_raw
        self.assertEqual(validate_projection(state_raw, projection_raw, **options)["state_revision"], self.base_revision + 2)
        third = deepcopy(second)
        third["state_revision"] += 1
        third["evidence_results"].append({"result": "SYNTHETIC_CHECKPOINT", "scope": "TEST_ONLY"})
        next(t for t in third["tasks"] if t["task_id"] == "W4")["next_action"] = "Synthetic checkpoint, not formal dispatch"
        third_raw, third_projection_raw, third_options = self.inputs(
            third, [], base_raw=state_raw,
            projection_updates={"source_master_sha256": proof("third master"), "source_state_sha256": proof("third state")})
        third_options["trusted_projection_raw"] = projection_raw
        self.assertEqual(validate_projection(third_raw, third_projection_raw, **third_options)["state_revision"],
                         self.base_revision + 3)
        self.assertEqual(third["evidence_results"][:len(self.base["evidence_results"])], self.base["evidence_results"])
        third["evidence_results"][0]["result"] = "ERASED"
        bad_raw, bad_projection_raw, bad_options = self.inputs(
            third, [], base_raw=state_raw,
            projection_updates={"source_master_sha256": proof("third master"), "source_state_sha256": proof("third state")})
        bad_options["trusted_projection_raw"] = projection_raw
        with self.assertRaisesRegex(ValueError, "Historical evidence"):
            validate_projection(bad_raw, bad_projection_raw, **bad_options)

    def test_same_revision_cannot_hide_changed_formal_state(self):
        state, transitions = self.candidate()
        state["state_revision"] = self.base_revision
        with self.assertRaisesRegex(ValueError, "increase the revision"):
            self.validate(state, transitions)

    def test_decision_history_cannot_be_rewritten_or_deleted(self):
        for mode in ("rewrite", "delete", "duplicate"):
            with self.subTest(mode=mode):
                state, transitions = self.candidate()
                if mode == "rewrite":
                    state["decisions"][0]["decision"] = "Changed original instruction"
                elif mode == "delete":
                    del state["decisions"][0]
                else:
                    state["decisions"][-1]["decision_id"] = self.last_decision
                with self.assertRaises(ValueError):
                    self.validate(state, transitions)

    def test_dependency_cannot_be_bypassed_by_advancing_final_state(self):
        state, _ = self.candidate()
        next(t for t in state["tasks"] if t["task_id"] == "W3").update(status="REVISION", accepted_submission=None)
        for status in ("READY", "WORKING", "SUBMITTED", "REVISION"):
            with self.subTest(status=status):
                next(t for t in state["tasks"] if t["task_id"] == "W4")["status"] = status
                state["next_tasks"] = []
                with self.assertRaisesRegex(ValueError, "dependency not accepted"):
                    self.validate(state, [])

    def test_final_accepted_dependency_cannot_hide_wrong_execution_order(self):
        state, transitions = self.candidate()
        transitions.insert(0, transitions.pop())
        with self.assertRaisesRegex(ValueError, "precedes dependency acceptance"):
            self.validate(state, transitions)

    def test_skipped_path_is_rejected_even_with_matching_authorization(self):
        state, transitions = self.candidate()
        transitions[2]["from"] = "REVISION"
        with self.assertRaisesRegex(ValueError, "Illegal task transition"):
            self.validate(state, transitions[2:])

    def test_missing_transition_is_not_inferred_from_snapshot(self):
        state, transitions = self.candidate()
        with self.assertRaisesRegex(ValueError, "complete recorded path"):
            self.validate(state, transitions[:3])

    def test_acceptance_requires_bound_evidence_submission_and_commander_record(self):
        for field in ("record_sha256", "submission_ref", "submission_sha256", "evidence_sha256"):
            with self.subTest(field=field):
                state, transitions = self.candidate()
                del transitions[2][field]
                with self.assertRaises(ValueError):
                    self.validate(state, transitions)
        state, transitions = self.candidate()
        state["decisions"][-1]["authority"] = "IMPLEMENTER"
        with self.assertRaisesRegex(ValueError, "commander decision"):
            self.validate(state, transitions)
        state, transitions = self.candidate()
        state["decisions"].pop()
        for step in transitions:
            step["decision_id"] = self.last_decision
        transitions[2]["record_ref"] = state["decisions"][-1]["source"]
        with self.assertRaisesRegex(ValueError, "Disposition requires a new commander decision"):
            self.validate(state, transitions)

    def test_stale_authorization_and_tampered_bytes_fail(self):
        state, transitions = self.candidate()
        for update in ({"base_revision": self.base_revision - 1}, {"base_state_sha256": proof("wrong base")},
                       {"projected_state_sha256": proof("old state")}, {"projection_sha256": proof("old projection")}):
            with self.subTest(update=update):
                with self.assertRaisesRegex(ValueError, "stale or out of scope"):
                    self.validate(state, transitions, authorization_updates=update)
        state_raw, projection_raw, options = self.inputs(state, transitions)
        options["authorization_raw"] += b" "
        with self.assertRaisesRegex(ValueError, "authorization digest mismatch"):
            validate_projection(state_raw, projection_raw, **options)

    def test_candidate_projection_cannot_supply_its_own_authorization(self):
        state, transitions = self.candidate()
        state_raw, projection_raw, options = self.inputs(state, transitions)
        del options["authorization_sha256"]
        with self.assertRaisesRegex(ValueError, "Missing independently registered"):
            validate_projection(state_raw, projection_raw, **options)
        with self.assertRaisesRegex(ValueError, "trusted base state"):
            validate_projection(state_raw, projection_raw)

    def test_unknown_semantic_version_status_and_required_fields_fail(self):
        for edit in (lambda s: s.update(semantic_version="0.3.0"),
                     lambda s: s.update(required_feature="unimplemented"),
                     lambda s: s["tasks"][5].update(status="DONE")):
            with self.subTest(edit=edit):
                state = deepcopy(self.base)
                edit(state)
                with self.assertRaises(ValueError):
                    validate_state(state)

    def test_bounded_optional_metadata_is_supported(self):
        state, transitions = self.candidate()
        state["metadata"] = {"display_note": "optional note"}
        self.assertEqual(self.validate(state, transitions)["status"], "PASS")
        state["metadata"] = {"display_note": "x" * 17000}
        with self.assertRaisesRegex(ValueError, "Metadata exceeds"):
            self.validate(state, transitions)

    def test_old_failures_and_accepted_artifacts_cannot_be_overwritten(self):
        state, transitions = self.candidate()
        state["evidence_results"][0]["result"] = "REPLACED"
        with self.assertRaisesRegex(ValueError, "Historical evidence"):
            self.validate(state, transitions)
        state, transitions = self.candidate()
        state["tasks"][0]["accepted_submission"] = "replacement.json"
        with self.assertRaisesRegex(ValueError, "Historical accepted submission"):
            self.validate(state, transitions)

    def test_historical_revision_integer_cannot_be_replaced_by_float(self):
        state, transitions = self.candidate()
        revision = state["commander_handoffs"][0]["base_revision"]
        self.assertIs(type(revision), int)
        state["commander_handoffs"][0]["base_revision"] = float(revision)
        with self.assertRaisesRegex(ValueError, "Commander handoff history"):
            self.validate(state, transitions)

    def test_historical_boolean_cannot_be_replaced_by_equal_integer(self):
        for collection in ("decisions", "evidence_results", "commander_handoffs"):
            with self.subTest(collection=collection):
                base = deepcopy(self.base)
                base[collection][0]["metadata"] = {"verified": True}
                base_raw = encode(base)
                base_projection = deepcopy(BOOTSTRAP_PROJECTION)
                base_projection["projected_state_sha256"] = digest(base_raw)
                base_projection["source_master_sha256"] = proof("synthetic approved master")
                base_projection["source_state_sha256"] = proof("synthetic approved state")
                state, transitions = self.candidate()
                state[collection][0]["metadata"] = {"verified": 1}
                state_raw, projection_raw, options = self.inputs(state, transitions, base_raw=base_raw)
                options["trusted_projection_raw"] = encode(base_projection)
                with self.assertRaisesRegex(ValueError, "unchanged prefix"):
                    validate_projection(state_raw, projection_raw, **options)

    def test_cyclic_dependency_and_contract_rewrite_fail(self):
        state, transitions = self.candidate()
        state["tasks"][0]["depends_on"] = ["R1"]
        with self.assertRaisesRegex(ValueError, "Cyclic task dependencies"):
            self.validate(state, transitions)
        state, transitions = self.candidate()
        next(t for t in state["tasks"] if t["task_id"] == "W4")["depends_on"] = ["C2"]
        with self.assertRaisesRegex(ValueError, "dependency contract changed"):
            self.validate(state, transitions)

    def test_unchanged_state_cannot_rebind_source_or_change_publisher(self):
        projection = json.loads(self.projection_raw)
        projection["source_master_sha256"] = proof("other source")
        with self.assertRaisesRegex(ValueError, "retain its trusted source binding"):
            validate_projection(self.base_raw, encode(projection))
        projection["formal_cutover_authorized"] = True
        with self.assertRaisesRegex(ValueError, "cutover requires separate authorization"):
            validate_projection_binding(self.base_raw, encode(projection))

    def test_invalid_evidence_path_and_duplicate_json_keys_fail(self):
        state, transitions = self.candidate()
        transitions[0]["record_ref"] = "../private/receipt.json"
        with self.assertRaisesRegex(ValueError, "Invalid evidence reference"):
            self.validate(state, transitions)
        field = f'"state_revision": {self.base_revision},'.encode("utf8")
        self.assertIn(field, self.projection_raw)
        projection_raw = self.projection_raw.replace(field, field + b" " + field, 1)
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            validate_projection_binding(self.base_raw, projection_raw)


if __name__ == "__main__":
    unittest.main()
