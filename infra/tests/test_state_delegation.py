"""Offline signed controls for the delegated D032 path and its signer."""
from base64 import b64encode
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from infra.sign_state_review import make_payload, sign_payload
from infra.state_delegation import AUTHORITY, CRITERIA, LEDGER, MANDATE, REVIEW, authorize
from infra.state_validation import W4_ROUTE_B, _canonical, _read, validate_projection
import test_owner_authority as owner

BASE_SHA, CANDIDATE_SHA = "a" * 40, "b" * 40
CRITERIA_SHA = "c" * 64
NOW = datetime(2030, 1, 2, tzinfo=timezone.utc)


def digest(raw):
    return sha256(raw).hexdigest()


class StateDelegationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.home = Path(temporary.name)
        cls.public = {}
        for actor in ("owner", "reviewer", "builder"):
            key = cls.home / (actor + ".pem")
            subprocess.run(["/usr/bin/openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)], check=True)
            public = subprocess.check_output(["/usr/bin/openssl", "pkey", "-in", str(key), "-pubout", "-outform", "DER"])
            cls.public[actor] = b64encode(public).decode("ascii")

    def setUp(self):
        fixture = owner.OwnerAuthorityTests()
        fixture.setUp()
        self.fixture = fixture
        self.base = fixture.cutover_state()
        self.base_parent = fixture.base_raw
        self.config = {"schema": "E1_STATE_DELEGATION_CONFIG_V1", "owner_public_key": self.public["owner"], "revoked_grants": []}
        self.grant = {"schema": MANDATE, "repository": "andyan77/E1", "issue": 12, "issued_at": owner.ISSUED,
                      "expires_at": owner.EXPIRES, "first_revision": 26, "last_revision": 28,
                      "reviewer_id": "independent_host", "reviewer_model": "claude-opus-5-5",
                      "reviewer_key": self.public["reviewer"], "max_microusd": 100,
                      "scopes": {"G1.1": ["CHECKPOINT"], "G3": ["READY>WORKING", "SUBMITTED>ACCEPTED"]},
                      "criteria_sha256": CRITERIA_SHA}

    def sign(self, payload, actor):
        return sign_payload(payload, self.home / (actor + ".pem"))

    def build(self, state=None, *, edit_grant=None, edit_review=None, license_signer="owner", review_signer="reviewer",
              edit_entry=None, transition=None, prior_charge=0, **changes):
        mandate = {**self.grant, **(edit_grant or {})}
        grant_raw = self.sign(mandate, license_signer)
        registered = digest(grant_raw)
        stage = "G1.1"
        if transition:
            stage = "G2" if transition["task_id"] == "W3" else "G3"
        evidence = {"schema": LEDGER, "grant_sha256": registered, "stage": stage, "criteria_sha256": CRITERIA_SHA,
                    "evidence_sha256": "d" * 64, "resource_sha256": "e" * 64, "increment_microusd": 35}
        evidence.update(edit_entry or {})
        if prior_charge:
            self.base["evidence_results"].append({**evidence, "increment_microusd": prior_charge})
        base_raw = owner.encode(self.base)
        target = deepcopy(self.base) if state is None else state
        target["state_revision"] = self.base["state_revision"] + 1
        target["evidence_results"] = [*target["evidence_results"], evidence]
        target_raw = owner.encode(target)
        projection_raw = owner.encode(owner.owner_projection(target_raw, target, base_raw))
        review = {"schema": REVIEW, "grant_sha256": registered, "base_sha": BASE_SHA, "candidate_sha": CANDIDATE_SHA,
                  "state_sha256": digest(target_raw), "projection_sha256": digest(projection_raw),
                  "stage": stage, "action": "CHECKPOINT" if not transition else transition["from"] + ">" + transition["to"],
                  "reviewer_id": "independent_host", "model": "claude-opus-5-5", "effort": "medium", "verdict": "PASS",
                  "reviewed_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "receipt_sha256": "f" * 64,
                  "report_sha256": "9" * 64, "transition": transition}
        review.update(edit_review or {})
        opts = {"config_raw": _canonical(self.config), "grant_raw": grant_raw, "registered_digest": registered,
                "review_raw": self.sign(review, review_signer), "now": NOW, "base_sha": BASE_SHA,
                "candidate_sha": CANDIDATE_SHA, "base_raw": base_raw, "state_raw": target_raw,
                "projection_raw": projection_raw, "frozen_criteria_sha256": CRITERIA_SHA}
        opts.update(changes)
        return opts

    def verify(self, opts, *, delegated=True):
        raw, proof = authorize(**opts)
        base_projection = owner.encode(owner.owner_projection(opts["base_raw"], self.base, self.base_parent))
        result = validate_projection(opts["state_raw"], opts["projection_raw"], trusted_state_raw=opts["base_raw"],
                                     trusted_projection_raw=base_projection, authorization_raw=raw,
                                     authorization_sha256=digest(raw), candidate_sha=opts["candidate_sha"],
                                     now=opts["now"], verified_delegation=delegated)
        return result, proof

    def test_exact_checkpoint_works_while_w4_is_queued(self):
        result, proof = self.verify(self.build())
        self.assertEqual(result["scope"], "DELEGATED_PROJECTION")
        self.assertEqual(proof["stage"], "G1.1")
        self.assertEqual(proof["declared_cumulative_microusd"], 35)
        with self.assertRaisesRegex(ValueError, "requires verified delegation"):
            self.verify(self.build(), delegated=False)

    def test_independent_approved_post_admission_acceptance(self):
        w4 = next(t for t in self.base["tasks"] if t["task_id"] == "W4")
        w4.update(status="SUBMITTED", depends_on=["C2"], metadata={"route_b": W4_ROUTE_B})
        target = deepcopy(self.base)
        ref, decision = "deliveries/W4/case/acceptance.json", f'D{len(target["decisions"]) + 1:03d}'
        target["decisions"].append({"decision_id": decision, "authority": AUTHORITY, "decision": "Synthetic delegated test",
                                    "source": ref, "affected_tasks": ["W4"]})
        task = next(t for t in target["tasks"] if t["task_id"] == "W4")
        task.update(status="ACCEPTED", accepted_submission="deliveries/W4/case/submission.json")
        transition = {"task_id": "W4", "from": "SUBMITTED", "to": "ACCEPTED", "record_ref": ref,
                      "decision_id": decision, "record_sha256": "d" * 64,
                      "submission_ref": task["accepted_submission"], "submission_sha256": "1" * 64,
                      "evidence_sha256": "2" * 64}
        self.assertEqual(self.verify(self.build(state=target, transition=transition))[1]["action"], "SUBMITTED>ACCEPTED")

    def w3_action(self, start, end, function="7"*64, evidence=None, verdict="PASS", edit_submission=None):
        target = deepcopy(self.base)
        ref = "deliveries/W3/new-round/review.json"
        decision = f'D{len(target["decisions"]) + 1:03d}'
        target["decisions"].append({"decision_id": decision, "authority": AUTHORITY,
                                    "decision": "Synthetic new-candidate W3 transition", "source": ref, "affected_tasks": ["W3"]})
        task = next(t for t in target["tasks"] if t["task_id"] == "W3")
        task["status"] = end
        if end in ("SUBMITTED", "ACCEPTED"):
            target["next_tasks"] = [x for x in target["next_tasks"] if x != "W3"]
        transition = {"task_id": "W3", "from": start, "to": end, "record_ref": ref,
                      "decision_id": decision, "record_sha256": "d"*64}
        review = {"verdict": verdict}
        entry = {}
        if end == "SUBMITTED":
            manifest = {"function_sha256": function, "submission_ref": f"deliveries/W3/new-{decision}/submission.json",
                        "submission_sha256": digest(decision.encode()), **(edit_submission or {})}
            review["w3"] = manifest
            entry["w3_submission"] = {"decision_id": decision, **manifest}
        if end == "ACCEPTED":
            prior = next(row["w3_submission"] for row in reversed(self.base["evidence_results"])
                         if "w3_submission" in row)
            manifest = {key: prior[key] for key in ("submission_ref", "submission_sha256")}
            manifest.update(edit_submission or {})
            task["accepted_submission"] = manifest["submission_ref"]
            review["w3"] = evidence
            transition.update(manifest, evidence_sha256=digest(_canonical(evidence)))
        return self.build(state=target, transition=transition, edit_review=review, edit_entry=entry)

    def consume_w3(self, target):
        result = self.verify(target)
        self.base_parent = target["base_raw"]
        self.base = _read(target["state_raw"])
        return result

    def w3_scores(self):
        assessor = {"model": "claude-opus-5-5", "effort": "medium", "contexts_sha256": "1"*64,
                    "originals_sha256": "2"*64, "answers": 92, "clear": 17, "stable": 18, "changed": 16,
                    "goal": 7, "boundary": 4, "critical_errors": 0, "hard_violations": 0}
        return {"function_sha256": "7"*64, "families_sha256": "3"*64, "reference_sha256": "4"*64,
                "lineage_sha256": "5"*64, "assessors": [assessor, {**assessor, "model": "gpt-6.2-sol",
                                                                    "contexts_sha256": "8"*64, "originals_sha256": "9"*64}]}

    def prepare_w3(self):
        self.grant.update(last_revision=30, max_microusd=200)
        self.grant["scopes"]["G2"] = ["REVISION>WORKING", "WORKING>SUBMITTED", "SUBMITTED>REVISION",
                                      "REVISION>SUBMITTED", "SUBMITTED>ACCEPTED"]
        task = next(t for t in self.base["tasks"] if t["task_id"] == "W3")
        task["status"] = "REVISION"
        self.consume_w3(self.w3_action("REVISION", "WORKING"))
        self.consume_w3(self.w3_action("WORKING", "SUBMITTED", function="0"*64))

    def test_w3_correction_recheck_and_actual_candidate_binding(self):
        self.prepare_w3()
        with self.assertRaisesRegex(ValueError, "verdict appropriate"):
            self.verify(self.w3_action("SUBMITTED", "REVISION"))
        with self.assertRaisesRegex(ValueError, "verdict appropriate"):
            self.verify(self.w3_action("SUBMITTED", "REVISION", verdict="NOT_VERIFIED"))
        self.consume_w3(self.w3_action("SUBMITTED", "REVISION", verdict="FAIL"))
        self.consume_w3(self.w3_action("REVISION", "SUBMITTED"))
        result, proof = self.consume_w3(self.w3_action("SUBMITTED", "ACCEPTED", evidence=self.w3_scores()))
        self.assertEqual(result["state_revision"], 30)
        self.assertEqual(proof["action"], "SUBMITTED>ACCEPTED")
        self.assertEqual([item["status"] for item in self.base["tasks"] if item["task_id"] == "W4"], ["QUEUED"])

    def test_w3_adoption_rejects_missing_mismatched_or_under_threshold_proof(self):
        self.prepare_w3()
        examples = (None, self.w3_scores())
        for evidence in examples:
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                self.verify(self.w3_action("SUBMITTED", "ACCEPTED", evidence=evidence))
        self.consume_w3(self.w3_action("SUBMITTED", "REVISION", verdict="FAIL"))
        prior = next(row["w3_submission"] for row in reversed(self.base["evidence_results"])
                     if "w3_submission" in row)
        for key in ("submission_ref", "submission_sha256"):
            with self.subTest(replay=key), self.assertRaisesRegex(ValueError, "fresh manifest"):
                self.verify(self.w3_action("REVISION", "SUBMITTED", edit_submission={key: prior[key]}))
        historical_ref = next(row["source"] for row in self.base["decisions"] if row.get("source"))
        with self.assertRaisesRegex(ValueError, "historical decision"):
            self.verify(self.w3_action("REVISION", "SUBMITTED", edit_submission={"submission_ref": historical_ref}))
        self.consume_w3(self.w3_action("REVISION", "SUBMITTED"))
        for substitution in ({"submission_sha256": "1"*64}, {"submission_ref": prior["submission_ref"]}):
            with self.subTest(substitution=substitution), self.assertRaisesRegex(ValueError, "exact submitted manifest"):
                self.verify(self.w3_action("SUBMITTED", "ACCEPTED", evidence=self.w3_scores(), edit_submission=substitution))
        for changes in ({"answers": 91}, {"clear": 16}, {"stable": 17}, {"changed": 15}, {"goal": 6}, {"boundary": 3},
                        {"critical_errors": 1}, {"hard_violations": 1}, {"contexts_sha256": "1"*64}):
            evidence = self.w3_scores()
            evidence["assessors"][1].update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "thresholds|must be distinct"):
                self.verify(self.w3_action("SUBMITTED", "ACCEPTED", evidence=evidence))

    def test_missing_or_disabled_current_grant_fails(self):
        for opts in (self.build(registered_digest=None), self.build(config_raw=_canonical({**self.config, "owner_public_key": None}))):
            with self.subTest(opts=opts.keys()), self.assertRaises(ValueError):
                authorize(**opts)

    def test_candidate_or_builder_cannot_issue_owner_mandate_or_review(self):
        for changes in ({"license_signer": "builder"}, {"review_signer": "builder"},
                        {"edit_grant": {"reviewer_key": self.public["owner"]}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                authorize(**self.build(**changes))

    def test_protected_revocation_rejects_old_signed_mandate(self):
        opts = self.build()
        cfg = {**self.config, "revoked_grants": [opts["registered_digest"]]}
        with self.assertRaisesRegex(ValueError, "revoked"):
            authorize(**{**opts, "config_raw": _canonical(cfg)})

    def test_signed_grant_cannot_be_reserialized_to_evade_its_identity(self):
        opts = self.build()
        altered = owner.encode(_read(opts["grant_raw"]))
        self.assertNotEqual(digest(altered), opts["registered_digest"])
        with self.assertRaisesRegex(ValueError, "canonical byte encoding"):
            authorize(**{**opts, "grant_raw": altered, "registered_digest": digest(altered)})

    def test_wrong_head_base_snapshot_source_and_review_prefix_fail(self):
        for field, value in (("candidate_sha", "0"*40), ("base_sha", "0"*40), ("state_sha256", "0"*64),
                             ("projection_sha256", "0"*64), ("grant_sha256", "0"*64)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "exact candidate and base"):
                authorize(**self.build(edit_review={field: value}))

    def test_reserved_readiness_and_release_cannot_be_delegated(self):
        for scopes in ({"G3": ["QUEUED>READY"]}, {"G2": ["QUEUED>READY"]}, {"W3": ["REVISION>WORKING"]}, {"release": ["CHECKPOINT"]}):
            with self.subTest(scopes=scopes), self.assertRaisesRegex(ValueError, "mandate scope|reserved"):
                authorize(**self.build(edit_grant={"scopes": scopes}))

    def test_inactive_expired_cross_repo_or_wrong_criterion_fail(self):
        for changes in ({"edit_grant": {"expires_at": owner.ISSUED}}, {"edit_grant": {"repository": "another/E1"}},
                        {"frozen_criteria_sha256": "0"*64},
                        {"edit_review": {"reviewed_at": owner.EXPIRES}}, {"edit_grant": {"last_revision": 25}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                authorize(**self.build(**changes))

    def test_cumulative_cost_and_state_changes_outside_scope_fail(self):
        bad = deepcopy(self.base)
        bad["current_phase"] = "Changed from reviewed scope"
        with self.assertRaisesRegex(ValueError, "reserved state fields"):
            authorize(**self.build(state=bad))
        bad = deepcopy(self.base)
        next(t for t in bad["tasks"] if t["task_id"] == "W3")["next_action"] = "Altered history"
        with self.assertRaisesRegex(ValueError, "reserved state fields"):
            authorize(**self.build(state=bad))
        with self.assertRaisesRegex(ValueError, "Cumulative"):
            authorize(**self.build(prior_charge=70))
        with self.assertRaisesRegex(ValueError, "resource record"):
            authorize(**self.build(edit_entry={"increment_microusd": True}))

    def test_nonpass_unpinned_profile_and_unlisted_stage_fail(self):
        for patch in ({"verdict": "NOT_VERIFIED"}, {"effort": "high"}, {"model": "another"}, {"stage": "GR"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                authorize(**self.build(edit_review=patch))

    def test_signer_requires_original_exact_independent_stage_and_actual_reads(self):
        opts = self.build()
        intent = _read(opts["review_raw"])["payload"]
        intent["review_project"] = "/review"
        report = {"finished_at": NOW.isoformat(), "candidate_sha256": "a"*64, "request_sha256": "b"*64, "request_id": "test",
                  "reviewer": "claude", "status": "PASS", "caller": "codex", "project": "/review",
                  "conclusion_scope": {"level": "stage", "stage": "E1.issue12.G1.1", "stage_status": "PASS"},
                  "identity": {"kind": "git_commit", "commit": CANDIDATE_SHA},
                  "coverage": {"read_files": ["03_STATE.json", "infra/state_projection.json", *CRITERIA]},
                  "peer_metadata": {"observed_model": "claude-opus-5-5", "session_id": "independent-test"}}
        def build_proof(changes):
            review = {**report, **changes}
            receipt = {k: review[k] for k in ("status", "conclusion_scope", "candidate_sha256", "request_sha256",
                                              "request_id", "reviewer")}
            receipt.update(observed_peer_model="claude-opus-5-5",
                           requested_peer_profile={"model": "claude-opus-5-5", "effort": "medium"},
                           report_sha256=digest(_canonical(review)))
            return _canonical(receipt), _canonical({**review, "report_sha256": receipt["report_sha256"]})
        receipt, raw = build_proof({})
        result = make_payload(intent, receipt, raw, NOW)
        self.assertEqual(result["receipt_sha256"], digest(receipt))
        for changes in ({"identity": {"kind": "worktree_artifacts"}}, {"coverage": {"read_files": []}},
                        {"caller": "claude"}, {"status": "NOT_VERIFIED"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                make_payload(intent, *build_proof(changes), NOW)

        correction = self.w3_action("SUBMITTED", "REVISION")
        correction_intent = _read(correction["review_raw"])["payload"]
        correction_intent["review_project"] = "/review"
        scope = {"level": "stage", "stage": "E1.issue12.G2.SUBMITTED-REVISION", "stage_status": "FAIL"}
        receipt, raw = build_proof({"status": "FAIL", "conclusion_scope": scope})
        self.assertEqual(make_payload(correction_intent, receipt, raw, NOW)["verdict"], "FAIL")
        with self.assertRaises(ValueError):
            make_payload(correction_intent, *build_proof({"conclusion_scope": scope}), NOW)
