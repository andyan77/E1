"""Validate a public state projection against an independently trusted snapshot.

Binding checks are safe in a public PR. Authorization checks must run from the
trusted verifier, with base bytes from a protected Git object and the authorization
digest from outside the candidate tree. An authority label or a candidate-supplied
digest is not an authorization. Private evidence is bound by digest, not published
or required to exist in this public repository.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re


AUTHORITY = "CTRL-E1-003"
# The user owns the project directly once the commander protocol is cancelled.
# Until a separately authorized cutover, the legacy authority remains valid.
OWNER = "E1_USER_OWNER"
PUBLISHERS = {AUTHORITY: ("DRIVE_CTRL-E1-003", False), OWNER: ("GITHUB_MAIN", True)}
DISPOSITION_AUTHORITIES = {AUTHORITY: ("COMMAND", "COMMAND_ACCEPTANCE"), OWNER: ("USER_OWNER",)}
MAX_AUTHORIZATION_VALIDITY = timedelta(days=14)
STATES = {"QUEUED", "READY", "WORKING", "SUBMITTED", "REVISION", "ACCEPTED"}
TRANSITIONS = {
    "QUEUED": {"READY"}, "READY": {"WORKING"},
    "WORKING": {"SUBMITTED"}, "SUBMITTED": {"ACCEPTED", "REVISION"},
    "REVISION": {"WORKING", "SUBMITTED"}, "ACCEPTED": set(),
}
TASK_IDS = {"P0", "W1", "C1", "W2", "C2", "W3", "W4", "M1", "R1"}
SUPPORTED_VERSIONS = {
    "semantic_version": "0.2.0",
    "professional_rubric_version": "E1_RC2",
    "extension_spec_version": "E1_RC3_EXTENSION_1.0.1",
    "semantic_addendum_version": "E1_RC3_SEMANTIC_ADDENDUM_1.0.1",
}
STATE_KEYS = set("""project_id release_id state_revision semantic_version
professional_rubric_version extension_spec_version repository_url
command_document_url collaboration_folder_url commander_session current_phase
baseline tasks next_tasks decisions evidence_results pending_submissions
resume_rule updated_at semantic_addendum_version commander_handoffs
execution_model""".split())
TASK_KEYS = ("task_id", "owner_role", "status", "depends_on", "accepted_submission", "next_action")
# Task records dropped by the engineering projection and restored by migration (P1a mapping).
RESTORED_TASK_KEYS = {
    "W1": set("acceptance_record accepted_batches all12_coverage_index progress".split()),
    "C1": {"acceptance_record"},
    "W2": set("""acceptance_record archive_reference author_delivery_status closed_revision frozen_spec_index
independent_review intake_record revision_checklist revision_decision revision_submission submitted_receipt""".split()),
    "C2": set("acceptance_record accepted_spec_index archive_reference execution_handoff".split()),
    "W3": set("""anonymization blind_review_status engineering_stage1 execution_base_revision execution_basis_decision
execution_handoff execution_window material_authoring professional_review review_dispatch revision_decision
targeted_revision unblinding_checkpoint""".split()),
    "W4": {"execution_model_reference"}, "M1": {"execution_model_reference"}, "R1": {"execution_model_reference"},
}
# Fields whose content is blind-review structure: only a withheld pointer may be public.
WITHHELD_ONLY = {("W3", "review_dispatch")}
WITHHELD_KEYS = {"withheld", "asset_ref", "json_pointer", "sha256"}
PRIVATE_KEYS = {"sealed_rounds", "anonymous_mapping", "reference_judgments", "raw_answers", "sealed_round_attempts",
                "answers", "original_answer", "answer_text", "mapping", "package_id", "case_id", "anonymous_case_id"}
# No word boundaries: IDs embedded in file names or CJK text must still match.
ANONYMOUS_ID = re.compile(r"[A-Z]-[0-9A-F]{16}")
# Locators with or without a scheme: "//host", known storage hosts, or a bare host/path.
LOCATOR = re.compile(r"//|(?:drive|docs)\.google\.|[A-Za-z0-9-]+\.(?:com|net|org|io|cn|dev|app|ai|co)(?:[/:]|$|[^A-Za-z0-9])")
MAX_RESTORED_FIELD_BYTES = 4096
BOOTSTRAP_PROJECTION = {
    "schema": "E1_STATE_PROJECTION_V1",
    "state_revision": 24,
    "decision_id": "D031",
    "authority": AUTHORITY,
    "formal_publisher": "DRIVE_CTRL-E1-003",
    "formal_cutover_authorized": False,
    "source_master_sha256": "fc037c99a4cf93ba10a6a3aaf78508ddb3152ea9fe9969733e9e9b43780ada7a",
    "source_state_sha256": "545c221fcd06b9b6b0b30307e25305dcfd36085156ce362fe21070eb48a7be81",
    "projected_state_sha256": "be84b7095d39278fccd8bc404a89b72e8d2abda97c7fe9153a0d0840ddf45128",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def _read(raw):
    require(isinstance(raw, bytes) and len(raw) <= 2_000_000, "Expected bounded JSON bytes")
    def reject_constant(value):
        raise ValueError("Non-finite JSON number")
    value = json.loads(raw, object_pairs_hook=_unique, parse_constant=reject_constant)
    require(isinstance(value, dict), "Expected a JSON object")
    return value


def _keys(value, required, optional=()):
    require(isinstance(value, dict), "Expected a JSON object")
    require(set(required) <= value.keys(), "Missing required fields")
    require(value.keys() <= set(required) | set(optional) | {"metadata"}, "Unknown required schema fields")
    if "metadata" in value:
        require(isinstance(value["metadata"], dict), "Metadata must be an object")
        require(len(json.dumps(value["metadata"], ensure_ascii=False, allow_nan=False).encode("utf8")) <= 16384,
                "Metadata exceeds the supported bound")


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _same_json(left, right):
    """Compare frozen JSON without Python's bool/int/float equality coercion."""
    def canonical(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf8")
    return canonical(left) == canonical(right)


def _reference(value):
    """Evidence references stay relative; they need not exist in the public tree."""
    require(isinstance(value, str) and bool(value) and "\\" not in value and ":" not in value,
            "Invalid evidence reference")
    path = PurePosixPath(value)
    require(not path.is_absolute() and ".." not in path.parts and path.as_posix() == value and value != ".",
            "Invalid evidence reference")


def validate_state(state):
    """Check the supported engineering projection without rewriting source records.

    Earlier archived schemas keep their original handoff verifier. This function
    neither inserts fields into historical records nor adapts their semantics.
    """
    _keys(state, STATE_KEYS)
    require(state["project_id"] == "E1_RC3", "Unsupported project")
    require(type(state["state_revision"]) is int and state["state_revision"] > 0, "Invalid state revision")
    require(all(state[key] == value for key, value in SUPPORTED_VERSIONS.items()), "Unsupported semantic or interface version")
    require(state_authority(state) in PUBLISHERS, "Unsupported commander")
    for key in ("release_id", "current_phase", "updated_at", "resume_rule", "repository_url",
                "command_document_url", "collaboration_folder_url"):
        require(isinstance(state[key], str) and bool(state[key].strip()), "Missing state text")
    require(isinstance(state["baseline"], dict) and isinstance(state["execution_model"], dict), "Invalid state records")
    for key in ("tasks", "next_tasks", "decisions", "evidence_results", "pending_submissions", "commander_handoffs"):
        require(isinstance(state[key], list), "Invalid state collection")
    tasks = {}
    for task in state["tasks"]:
        task_id = task.get("task_id")
        require(isinstance(task_id, str) and task_id in TASK_IDS and task_id not in tasks, "Invalid or duplicate task")
        _keys(task, TASK_KEYS, RESTORED_TASK_KEYS.get(task_id, ()))
        for key in task.keys() - set(TASK_KEYS) - {"metadata"}:
            _restored_value(task_id, key, task[key])
        require(isinstance(task["status"], str) and task["status"] in STATES, "Unknown task state")
        deps = task["depends_on"]
        require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                and len(set(deps)) == len(deps) and task_id not in deps and set(deps) <= TASK_IDS,
                "Illegal task dependencies")
        require(all(isinstance(task[k], str) and task[k].strip() for k in ("owner_role", "next_action")), "Missing task text")
        if task["status"] == "ACCEPTED":
            _reference(task["accepted_submission"])
        else:
            require(task["accepted_submission"] is None, "Unaccepted task has an accepted submission")
        tasks[task_id] = task
    require(tasks.keys() == TASK_IDS, "Task inventory changed; an approved contract update is required")
    graph = {k: set(t["depends_on"]) for k, t in tasks.items()}
    while graph:
        ready = {k for k, deps in graph.items() if not deps}
        require(bool(ready), "Cyclic task dependencies")
        graph = {k: deps - ready for k, deps in graph.items() if k not in ready}
    for task in tasks.values():
        if task["status"] != "QUEUED":
            require(all(tasks[d]["status"] == "ACCEPTED" for d in task["depends_on"]), "Required dependency not accepted")
    require(all(isinstance(k, str) and k in tasks and tasks[k]["status"] in ("READY", "WORKING", "REVISION")
                for k in state["next_tasks"]), "Invalid next task")
    require(len(set(state["next_tasks"])) == len(state["next_tasks"]), "Duplicate next task")
    require(bool(state["decisions"]), "Missing decision history")
    for number, decision in enumerate(state["decisions"], 1):
        _keys(decision, ("decision_id", "authority", "decision", "affected_tasks"), ("source", "reason"))
        require(decision["decision_id"] == f"D{number:03d}", "Decision IDs must be unique and consecutive")
        require(all(isinstance(decision[k], str) and decision[k].strip() for k in ("authority", "decision")), "Invalid decision")
        affected = decision["affected_tasks"]
        require(isinstance(affected, list) and all(isinstance(k, str) and k in tasks for k in affected)
                and len(set(affected)) == len(affected), "Invalid decision task binding")
    return tasks


def _restored_value(task_id, key, value):
    """Restored history is public: bounded, no locators, anonymous IDs or private answer structures."""
    if (task_id, key) in WITHHELD_ONLY:
        require(isinstance(value, dict) and value.keys() == WITHHELD_KEYS
                and value["withheld"] == "BLIND_OR_PRIVATE_STRUCTURED_DATA" and _hash(value["sha256"])
                and isinstance(value["asset_ref"], str) and re.fullmatch(r"asset:[A-Z0-9-]+#[^\s#]+", value["asset_ref"])
                and isinstance(value["json_pointer"], str) and re.fullmatch(r"/tasks/\d+/" + key, value["json_pointer"]),
                "Blind-review field must be a withheld pointer")
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False)
    require(len(raw.encode("utf8")) <= MAX_RESTORED_FIELD_BYTES, "Restored field exceeds the supported bound")
    require(not LOCATOR.search(raw) and not ANONYMOUS_ID.search(raw), "Restored field carries a locator or anonymous ID")
    def keys(item):
        if isinstance(item, dict):
            require(not item.keys() & PRIVATE_KEYS, "Restored field carries private review structure")
            for child in item.values():
                keys(child)
        elif isinstance(item, list):
            for child in item:
                keys(child)
    keys(value)


def state_authority(state):
    session = state.get("commander_session")
    return re.split(r"[:：]", session)[0] if isinstance(session, str) else None


def _instant(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
            "Authorization time must be UTC seconds (YYYY-MM-DDTHH:MM:SSZ)")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def validate_validity(record, now=None):
    """Owner authorizations are short-lived: issued, not expired, bounded window."""
    issued, expires = _instant(record.get("issued_at")), _instant(record.get("expires_at"))
    now = now or datetime.now(timezone.utc)
    require(issued < expires <= issued + MAX_AUTHORIZATION_VALIDITY, "Authorization validity window is invalid")
    require(issued <= now < expires, "Authorization is not yet valid or has expired")


def validate_projection_binding(state_raw, projection_raw):
    """Public self-consistency only. This result does not authorize a state change."""
    state, projection = _read(state_raw), _read(projection_raw)
    validate_state(state)
    _keys(projection, BOOTSTRAP_PROJECTION.keys())
    require(projection["schema"] == "E1_STATE_PROJECTION_V1", "Unsupported state projection schema")
    require(projection["authority"] in PUBLISHERS
            and projection["formal_publisher"] == PUBLISHERS[projection["authority"]][0]
            and projection["formal_cutover_authorized"] is PUBLISHERS[projection["authority"]][1],
            "Formal publisher or cutover requires separate authorization")
    require(state_authority(state) == projection["authority"], "State commander does not match projection authority")
    require(type(projection["state_revision"]) is int and projection["state_revision"] == state["state_revision"]
            and projection["decision_id"] == state["decisions"][-1]["decision_id"], "Projection revision or decision mismatch")
    require(all(_hash(projection[k]) for k in ("source_master_sha256", "source_state_sha256", "projected_state_sha256")),
            "Invalid projection source digest")
    require(sha256(state_raw).hexdigest() == projection["projected_state_sha256"], "State does not match projection digest")
    return {"status": "PASS", "scope": "PROJECTION_BINDING", "state_revision": state["state_revision"]}


def validate_projection(candidate_state_raw, candidate_projection_raw, *, trusted_state_raw=None,
                        trusted_projection_raw=None, authorization_raw=None, authorization_sha256=None, now=None):
    """Validate independently authorized advancement from a trusted base snapshot.

    The caller supplies trust: use protected verifier Git objects and an externally
    registered authorization digest, never values selected by the candidate. A
    missing projection in the original Git base is supported only for its pinned
    Revision 24 state bytes. Without a trusted base, only that snapshot can pass.
    """
    validate_projection_binding(candidate_state_raw, candidate_projection_raw)
    state, projection = _read(candidate_state_raw), _read(candidate_projection_raw)
    if trusted_state_raw is None:
        require(sha256(candidate_state_raw).hexdigest() == BOOTSTRAP_PROJECTION["projected_state_sha256"],
                "A trusted base state is required for progression")
        trusted_state_raw = candidate_state_raw
    base = _read(trusted_state_raw)
    base_tasks = validate_state(base)
    if trusted_projection_raw is None:
        require(sha256(trusted_state_raw).hexdigest() == BOOTSTRAP_PROJECTION["projected_state_sha256"],
                "A trusted projection is required beyond the migration snapshot")
        base_projection = BOOTSTRAP_PROJECTION
    else:
        validate_projection_binding(trusted_state_raw, trusted_projection_raw)
        base_projection = _read(trusted_projection_raw)
    result = {"status": "PASS", "scope": "AUTHORIZED_PROJECTION", "base_revision": base["state_revision"],
              "state_revision": state["state_revision"], "decision_id": projection["decision_id"],
              "changed": candidate_state_raw != trusted_state_raw}
    if not result["changed"]:
        require(_same_json(projection, base_projection), "Unchanged state must retain its trusted source binding")
        return result
    require(state["state_revision"] > base["state_revision"], "Changed state must increase the revision")
    require(_same_json(state["decisions"][:len(base["decisions"])], base["decisions"])
            and len(state["decisions"]) >= len(base["decisions"]), "Decision history must remain an unchanged prefix")
    require(_same_json(state["evidence_results"][:len(base["evidence_results"])], base["evidence_results"]),
            "Historical evidence must remain an unchanged prefix")
    require(_same_json(state["commander_handoffs"][:len(base["commander_handoffs"])], base["commander_handoffs"]),
            "Commander handoff history must remain an unchanged prefix")
    require(_same_json(state["baseline"], base["baseline"]), "Historical baseline changed")
    tasks = {t["task_id"]: t for t in state["tasks"]}
    require(all(_same_json(tasks[k]["depends_on"], t["depends_on"]) for k, t in base_tasks.items()), "Task dependency contract changed")
    require(all(_same_json(tasks[k]["accepted_submission"], t["accepted_submission"]) for k, t in base_tasks.items()
                if t["status"] == "ACCEPTED"), "Historical accepted submission changed")
    require(all(projection[k] != base_projection[k] for k in ("source_master_sha256", "source_state_sha256")),
            "New formal state requires new source snapshot digests")
    base_authority, authority = base_projection["authority"], projection["authority"]
    require(base_authority == authority or (base_authority, authority) == (AUTHORITY, OWNER),
            "Authority can only move from the commander to the user owner")
    if authority == OWNER:
        # Git is the formal source: the state is its own source and chains to the base state.
        require(projection["source_state_sha256"] == projection["projected_state_sha256"]
                and projection["source_master_sha256"] == sha256(trusted_state_raw).hexdigest(),
                "Owner projection must chain to the trusted base state")
    require(isinstance(authorization_raw, bytes) and _hash(authorization_sha256), "Missing independently registered state authorization")
    require(sha256(authorization_raw).hexdigest() == authorization_sha256, "State authorization digest mismatch")
    authorization = _read(authorization_raw)
    common = ("schema", "status", "authority", "base_revision", "base_state_sha256",
              "state_revision", "projected_state_sha256", "projection_sha256", "decision_id", "transitions")
    if authority == OWNER:
        _keys(authorization, common + ("issued_at", "expires_at", "cutover", "user_instruction"))
        require(authorization["schema"] == "E1_STATE_AUTHORIZATION_V2" and authorization["authority"] == OWNER,
                "Invalid state authorization")
        require(authorization["cutover"] is (base_authority != OWNER), "Cutover flag does not match the authority change")
        require(isinstance(authorization["user_instruction"], str) and authorization["user_instruction"].strip(),
                "Owner authorization must quote the user instruction")
        validate_validity(authorization, now)
    else:
        _keys(authorization, common)
        require(authorization["schema"] == "E1_STATE_AUTHORIZATION_V1" and authorization["authority"] == AUTHORITY,
                "Invalid state authorization")
    require(authorization["status"] == "STATE_PROJECTION_AUTHORIZED", "Invalid state authorization")
    expected = {"base_revision": base["state_revision"], "base_state_sha256": sha256(trusted_state_raw).hexdigest(),
                "state_revision": state["state_revision"], "projected_state_sha256": sha256(candidate_state_raw).hexdigest(),
                "projection_sha256": sha256(candidate_projection_raw).hexdigest(), "decision_id": projection["decision_id"]}
    require(all(type(authorization[k]) is type(v) and authorization[k] == v for k, v in expected.items()),
            "State authorization is stale or out of scope")
    # Execution checkpoints can continue an existing mandate. New dispositions
    # still need a new commander decision, with evidence bound by this approval.
    decisions = {d["decision_id"]: d for d in state["decisions"]}
    new_decisions = {d["decision_id"] for d in state["decisions"][len(base["decisions"]):]}
    transitions = authorization["transitions"]
    require(isinstance(transitions, list), "Invalid transition records")
    current = {k: task["status"] for k, task in base_tasks.items()}
    for transition in transitions:
        _keys(transition, ("task_id", "from", "to", "decision_id", "record_ref", "record_sha256"),
              ("submission_ref", "submission_sha256", "evidence_sha256"))
        task_id, start, end = transition["task_id"], transition["from"], transition["to"]
        require(isinstance(task_id, str) and task_id in current and isinstance(start, str)
                and isinstance(end, str) and start == current[task_id] and end in TRANSITIONS[start], "Illegal task transition")
        require(all(current[d] == "ACCEPTED" for d in tasks[task_id]["depends_on"]), "Transition precedes dependency acceptance")
        require(isinstance(transition["decision_id"], str), "Invalid transition decision ID")
        decision = decisions.get(transition["decision_id"])
        require(decision is not None and task_id in decision["affected_tasks"], "Transition lacks an applicable decision binding")
        _reference(transition["record_ref"])
        require(_hash(transition["record_sha256"]), "Transition lacks evidence digest")
        if end in ("ACCEPTED", "REVISION"):
            require(transition["decision_id"] in new_decisions, "Disposition requires a new commander decision")
            require(decision["authority"] in DISPOSITION_AUTHORITIES[authority]
                    and decision.get("source") == transition["record_ref"], "Disposition lacks a commander decision")
        if end == "ACCEPTED":
            require(transition.get("submission_ref") == tasks[task_id]["accepted_submission"]
                    and _hash(transition.get("submission_sha256")) and _hash(transition.get("evidence_sha256")),
                    "Acceptance lacks bound submission and verification evidence")
        else:
            require(not {"submission_ref", "submission_sha256", "evidence_sha256"} & transition.keys(),
                    "Acceptance evidence attached to a non-acceptance transition")
        current[task_id] = end
    require(current == {k: task["status"] for k, task in tasks.items()}, "Task progression lacks a complete recorded path")
    return result
