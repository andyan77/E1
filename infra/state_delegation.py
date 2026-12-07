"""Verify a bounded owner mandate and a separately signed exact state review."""
import base64
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from .state_validation import OWNER, TRANSITIONS, _canonical, _hash, _instant, _read, _reference, _same_json, require
else:
    from state_validation import OWNER, TRANSITIONS, _canonical, _hash, _instant, _read, _reference, _same_json, require


CONFIG = "infra/state_delegation.json"
REPOSITORY = "andyan77/E1"
MANDATE = "E1_STATE_DELEGATION_V1"
REVIEW = "E1_STATE_DELEGATED_REVIEW_V1"
LEDGER = "E1_DELEGATED_STATE_EVIDENCE_V1"
AUTHORITY = "USER_DELEGATED_REVIEW"
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")
MODELS = {"gpt-6.2-sol", "claude-opus-5-5"}
STAGES = {"G1.1": None, "G1.2": None, "G2": "W3", "GR": None, "G3": "W4", "G4": "M1", "G5": "R1"}
CRITERIA = ("01_IMPLEMENTATION_PLAN.md", "02_SEMANTIC_CONTRACT.md",
            "deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/REVIEW-ADAPTER.md",
            "infra/contracts/expert-review/W4_DEPENDENCY_CONTRACT_V0_3/W4_DEPENDENCY_CONTRACT.md")


def fields(data, names):
    require(isinstance(data, dict) and data.keys() == set(names.split()), "Unexpected delegation fields")


def public_key(value):
    try:
        public = base64.b64decode(value, validate=True)
    except (TypeError, ValueError):
        raise ValueError("Invalid delegation public key encoding") from None
    require(len(public) == 44 and public.startswith(ED25519_SPKI), "Delegation requires an Ed25519 public key")
    return public


def signature_payload(raw, key, schema):
    require(isinstance(raw, bytes) and len(raw) <= 16384, "Missing or oversized delegation envelope")
    envelope = _read(raw)
    fields(envelope, "payload signature")
    require(raw == _canonical(envelope), "Signed envelope must use the canonical byte encoding")
    payload = envelope["payload"]
    require(isinstance(payload, dict) and payload.get("schema") == schema, "Wrong delegation signature purpose")
    public = public_key(key)
    try:
        signature = base64.b64decode(envelope["signature"], validate=True)
    except (TypeError, ValueError):
        raise ValueError("Invalid delegation signature encoding") from None
    require(len(signature) == 64 and base64.b64encode(signature).decode("ascii") == envelope["signature"],
            "Delegation requires a canonical Ed25519 signature")
    with TemporaryDirectory(prefix="e1-signature-") as folder:
        path = Path(folder)
        (path / "public.der").write_bytes(public)
        (path / "signature").write_bytes(signature)
        (path / "message").write_bytes(_canonical(payload))
        verified = subprocess.run(
            ["/usr/bin/openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-inkey",
             str(path / "public.der"), "-rawin", "-in", str(path / "message"), "-sigfile", str(path / "signature")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
    require(verified.returncode == 0, "Delegation signature could not be verified")
    return payload


def criteria_digest(files):
    return sha256(_canonical({path: sha256(files[path]).hexdigest() for path in CRITERIA})).hexdigest()


def permitted(stage, action):
    if action == "CHECKPOINT":
        return stage in STAGES
    if STAGES.get(stage) is None or not isinstance(action, str) or action.count(">") != 1:
        return False
    start, end = action.split(">")
    if stage == "G2" and start in ("QUEUED", "READY"):
        return False
    return end in TRANSITIONS.get(start, ()) and (stage, end) != ("G3", "READY")


def required_verdict(action):
    return "FAIL" if action == "SUBMITTED>REVISION" else "PASS"


def verify_w3_scores(evidence, function_sha256):
    fields(evidence, "function_sha256 families_sha256 reference_sha256 lineage_sha256 assessors")
    require(evidence["function_sha256"] == function_sha256
            and all(_hash(evidence[k]) for k in ("function_sha256", "families_sha256", "reference_sha256", "lineage_sha256")),
            "W3 evidence must bind the submitted function and sealed reference")
    assessors = evidence["assessors"]
    require(isinstance(assessors, list) and len(assessors) == 2, "W3 needs two independent assessors")
    models, contexts, originals = set(), set(), set()
    for assessor in assessors:
        fields(assessor, "model effort contexts_sha256 originals_sha256 answers clear stable changed goal boundary "
                         "critical_errors hard_violations")
        require(isinstance(assessor["model"], str) and assessor["model"] in MODELS and assessor["effort"] == "medium",
                "W3 assessor profile does not match the frozen requirement")
        require(_hash(assessor["contexts_sha256"]) and _hash(assessor["originals_sha256"]),
                "W3 assessor context or original answer is unbound")
        models.add(assessor["model"])
        contexts.add(assessor["contexts_sha256"])
        originals.add(assessor["originals_sha256"])
        limits = {"answers": (92, 92), "clear": (17, 20), "stable": (18, 20), "changed": (16, 20),
                  "goal": (7, 8), "boundary": (4, 4), "critical_errors": (0, 0), "hard_violations": (0, 0)}
        require(all(type(assessor[k]) is int and low <= assessor[k] <= high for k, (low, high) in limits.items()),
                "W3 does not meet the original per-assessor denominators and thresholds")
    require(models == MODELS and len(contexts) == len(originals) == 2,
            "W3 assessor profiles, sealed contexts and originals must be distinct")


def verify_w3_candidate(base, review, entry):
    action = review["action"]
    if review["stage"] != "G2" or action not in ("WORKING>SUBMITTED", "REVISION>SUBMITTED", "SUBMITTED>ACCEPTED"):
        require("w3" not in review and "w3_submission" not in entry, "Unexpected W3 candidate evidence")
        return
    transition = review["transition"]
    if action.endswith(">SUBMITTED"):
        submission = review.get("w3")
        fields(submission, "function_sha256 submission_ref submission_sha256")
        _reference(submission["submission_ref"])
        require(_hash(submission["function_sha256"]) and _hash(submission["submission_sha256"])
                and _same_json(entry.get("w3_submission"), {"decision_id": transition["decision_id"], **submission}),
                "W3 submission must record the exact fresh function and manifest")
        require(submission["submission_ref"] not in {row.get("source") for row in base["decisions"]},
                "W3 cannot submit a historical decision as a new object")
        for prior in base["evidence_results"]:
            if not isinstance(prior, dict) or prior.get("schema") != LEDGER or "w3_submission" not in prior:
                continue
            previous = prior["w3_submission"]
            require(submission["submission_ref"] != previous["submission_ref"]
                    and submission["submission_sha256"] != previous["submission_sha256"],
                    "W3 must submit a fresh manifest without replacing a previous one")
        return
    require("w3_submission" not in entry, "Acceptance cannot register a replacement submission")
    decision = next((row for row in reversed(base["decisions"]) if "W3" in row["affected_tasks"]), None)
    require(decision is not None and decision.get("authority") == AUTHORITY,
            "W3 delegation requires a fresh recorded submission, separate from historical W3")
    submission = next((row["w3_submission"] for row in reversed(base["evidence_results"])
                       if isinstance(row, dict) and row.get("schema") == LEDGER and row.get("stage") == "G2"
                       and isinstance(row.get("w3_submission"), dict)
                       and row["w3_submission"].get("decision_id") == decision["decision_id"]), None)
    require(submission is not None, "W3 acceptance has no current submitted function")
    require(transition.get("submission_ref") == submission["submission_ref"]
            and transition.get("submission_sha256") == submission["submission_sha256"],
            "W3 acceptance must record the exact submitted manifest and reference")
    verify_w3_scores(review.get("w3"), submission["function_sha256"])
    require(transition.get("evidence_sha256") == sha256(_canonical(review["w3"])).hexdigest(),
            "W3 acceptance must bind the exact sealed evaluation summary")


def verify_mandate(config_raw, grant_raw, registered_digest, now):
    config = _read(config_raw)
    fields(config, "schema owner_public_key revoked_grants")
    require(config["schema"] == "E1_STATE_DELEGATION_CONFIG_V1" and isinstance(config["owner_public_key"], str),
            "State delegation is disabled in the protected verifier")
    require(isinstance(config["revoked_grants"], list) and all(_hash(x) for x in config["revoked_grants"]),
            "Invalid protected revocation list")
    require(isinstance(grant_raw, bytes) and _hash(registered_digest)
            and sha256(grant_raw).hexdigest() == registered_digest, "Mandate is absent from the current trusted register")
    require(registered_digest not in config["revoked_grants"], "Mandate has been revoked")
    grant = signature_payload(grant_raw, config["owner_public_key"], MANDATE)
    fields(grant, "schema repository issue issued_at expires_at first_revision last_revision "
           "reviewer_id reviewer_model reviewer_key max_microusd scopes criteria_sha256")
    require(grant["repository"] == REPOSITORY and type(grant["issue"]) is int and grant["issue"] == 12,
            "Mandate belongs to another repository or issue")
    issued, expires = _instant(grant["issued_at"]), _instant(grant["expires_at"])
    require(issued <= now < expires <= issued + timedelta(days=14), "Mandate lifetime is invalid")
    first, last = grant["first_revision"], grant["last_revision"]
    require(type(first) is type(last) is int and 0 < first <= last < first + 14, "Invalid mandate revision range")
    require(isinstance(grant["reviewer_id"], str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", grant["reviewer_id"])
            and isinstance(grant["reviewer_model"], str) and grant["reviewer_model"] in MODELS
            and public_key(grant["reviewer_key"]) != public_key(config["owner_public_key"]),
            "An enrolled independent reviewer is required")
    require(type(grant["max_microusd"]) is int and grant["max_microusd"] >= 0, "Invalid mandate budget")
    scopes = grant["scopes"]
    require(_hash(grant["criteria_sha256"]) and isinstance(scopes, dict) and scopes
            and set(scopes) <= STAGES.keys(), "Invalid mandate scope")
    require(all(isinstance(actions, list) and actions
                and all(isinstance(action, str) and permitted(stage, action) for action in actions)
                and len(set(actions)) == len(actions) for stage, actions in scopes.items()),
            "Mandate includes a reserved or unknown action")
    return grant, issued, expires


def verify_review(grant, review_raw, issued, expires, now, identities):
    review = signature_payload(review_raw, grant["reviewer_key"], REVIEW)
    fields({k: v for k, v in review.items() if k != "w3"},
           "schema grant_sha256 base_sha candidate_sha state_sha256 projection_sha256 stage action "
           "reviewer_id model effort verdict reviewed_at receipt_sha256 report_sha256 transition")
    require(all(review[k] == v for k, v in identities.items()), "Review does not bind the exact candidate and base")
    checked = _instant(review["reviewed_at"])
    require(issued <= checked <= now < expires, "Review is outside the active mandate")
    require(review["reviewer_id"] == grant["reviewer_id"] and review["model"] == grant["reviewer_model"]
            and review["effort"] == "medium" and review["verdict"] == required_verdict(review["action"])
            and _hash(review["receipt_sha256"]) and _hash(review["report_sha256"]),
            "A signed independent stage verdict appropriate to this action is required")
    stage, action = review["stage"], review["action"]
    require(isinstance(stage, str) and isinstance(action, str) and action in grant["scopes"].get(stage, ()),
            "Review action is outside the mandate")
    return review


def verify_delta(base, target, review, grant):
    stage, action = review["stage"], review["action"]
    revision = target["state_revision"]
    require(type(revision) is int and revision == base["state_revision"] + 1
            and grant["first_revision"] <= revision <= grant["last_revision"], "State revision is outside the mandate")
    before, after = base["evidence_results"], target["evidence_results"]
    require(len(after) == len(before) + 1 and _same_json(before, after[:-1]), "Delegation must append one evidence record")
    entry = after[-1]
    fields({k: v for k, v in entry.items() if k != "w3_submission"},
           "schema grant_sha256 stage criteria_sha256 evidence_sha256 resource_sha256 increment_microusd")
    require(entry["schema"] == LEDGER and entry["grant_sha256"] == review["grant_sha256"]
            and entry["stage"] == stage and entry["criteria_sha256"] == grant["criteria_sha256"]
            and _hash(entry["evidence_sha256"]) and _hash(entry["resource_sha256"])
            and type(entry["increment_microusd"]) is int and entry["increment_microusd"] >= 0,
            "Delegated evidence or resource record is invalid")
    spent = sum(row["increment_microusd"] for row in after if isinstance(row, dict)
                and row.get("schema") == LEDGER and row.get("grant_sha256") == entry["grant_sha256"])
    require(spent <= grant["max_microusd"], "Cumulative delegated resource amount exceeds the mandate")

    transition = review["transition"]
    ignored = {"state_revision", "updated_at", "evidence_results"}
    if action == "CHECKPOINT":
        require(transition is None, "A checkpoint cannot carry a task transition")
    else:
        require(isinstance(transition, dict), "A delegated transition needs a bound record")
        task = STAGES[stage]
        start, end = action.split(">")
        require(transition.get("task_id") == task and transition.get("from") == start and transition.get("to") == end
                and transition.get("record_sha256") == entry["evidence_sha256"],
                "Transition differs from the reviewed task or evidence")
        allowed = {"status", "next_action", "accepted_submission"}
        require(_same_json([r["task_id"] for r in base["tasks"]], [r["task_id"] for r in target["tasks"]]),
                "Task inventory or order changed")
        for old, new in zip(base["tasks"], target["tasks"], strict=True):
            keys = old.keys() | new.keys()
            frozen = keys - allowed if old["task_id"] == task else keys
            require(all(key in old and key in new and _same_json(old[key], new[key]) for key in frozen),
                    "Delegation changed unrelated or frozen task fields")
        require(_same_json([x for x in base["next_tasks"] if x != task],
                           [x for x in target["next_tasks"] if x != task]), "Delegation changed another task's queue")
        require(len(target["decisions"]) == len(base["decisions"]) + 1,
                "A delegated transition requires a new provenance-bound decision")
        decision = target["decisions"][-1]
        require(decision["authority"] == AUTHORITY and decision["affected_tasks"] == [task]
                and decision["decision_id"] == transition.get("decision_id")
                and decision.get("source") == transition.get("record_ref"),
                "Delegation decision is not bound to its reviewer and task")
        ignored.update(("tasks", "next_tasks", "decisions"))
    verify_w3_candidate(base, review, entry)
    require(_same_json({k: v for k, v in base.items() if k not in ignored},
                       {k: v for k, v in target.items() if k not in ignored}),
            "Delegation changed reserved state fields")
    return transition, spent


def authorize(*, config_raw, grant_raw, registered_digest, review_raw, now, base_sha, candidate_sha,
              base_raw, state_raw, projection_raw, frozen_criteria_sha256):
    """Return a validator-only projection binding, never a registerable V2 owner record."""
    grant, issued, expires = verify_mandate(config_raw, grant_raw, registered_digest, now)
    require(grant["criteria_sha256"] == frozen_criteria_sha256, "Frozen criteria changed after the mandate")
    review = verify_review(grant, review_raw, issued, expires, now, {
        "grant_sha256": registered_digest, "base_sha": base_sha, "candidate_sha": candidate_sha,
        "state_sha256": sha256(state_raw).hexdigest(), "projection_sha256": sha256(projection_raw).hexdigest(),
    })
    base, target, projection = _read(base_raw), _read(state_raw), _read(projection_raw)
    require(projection["authority"] == OWNER, "Delegation cannot change project ownership")
    transition, spent = verify_delta(base, target, review, grant)
    binding = {"schema": "E1_STATE_DERIVED_DELEGATION_V1", "status": "STATE_PROJECTION_AUTHORIZED",
               "authority": OWNER, "base_revision": base["state_revision"], "base_state_sha256": sha256(base_raw).hexdigest(),
               "state_revision": target["state_revision"], "projected_state_sha256": review["state_sha256"],
               "projection_sha256": review["projection_sha256"], "decision_id": projection["decision_id"],
               "transitions": [transition] if transition else [], "candidate_sha": candidate_sha}
    proof = {"grant_sha256": registered_digest, "review_sha256": sha256(review_raw).hexdigest(),
             "receipt_sha256": review["receipt_sha256"], "report_sha256": review["report_sha256"],
             "stage": review["stage"], "action": review["action"], "reviewed_at": review["reviewed_at"],
             "expires_at": grant["expires_at"],
             "declared_cumulative_microusd": spent}
    return _canonical(binding), proof
