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
W4_ROUTE_B_CONTRACT = "infra/contracts/expert-review/W4_DEPENDENCY_CONTRACT_V0_3/W4_DEPENDENCY_CONTRACT.md"
W4_ROUTE_B_DECISION = "infra/contracts/expert-review/W4_DEPENDENCY_CONTRACT_V0_2/D1_OWNER_DECISION.json"
W4_ROUTE_B = {
    "route": "B",
    "contract_ref": W4_ROUTE_B_CONTRACT,
    "contract_sha256": "86821d4c8eb62ffedf73b50602a53d194f052df5082bbb9a614c386d722ee0b7",
    "d1_ref": W4_ROUTE_B_DECISION,
    "d1_sha256": "2b9c5bfd802db1c33cdad05a12b20d9e65d6366217ca9213ca1f5f77556a9c58",
}
W4_READINESS_PROOFS = (
    "coverage_and_budget_sha256", "owner_resource_approval_sha256", "pilot_and_control_sha256",
    "independent_facts_sha256", "reviewer_reliability_sha256",
)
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
# Historical task records dropped by the engineering projection and restored by migration.
# They are frozen history: only the exact values reviewed in P1b (canonical-JSON SHA-256 per
# task and field) may appear. Any other content, including new structures that could carry
# reviewer mappings, answers or private locators, needs an approved contract update.
RESTORED_FIELD_SHA256 = {
    "W1": {
        "accepted_batches": "eace2ea15d3cde3a81a33b438a64a105dc676a47e1a109b9cd6f5413aae90ca9",
        "progress": "1cf631cf9aba3864f6b3392f7f358b4bd46a411cb2161b8c8dc715a8b4b0c4aa",
        "acceptance_record": "a1d8cbb066191ea63f540355843b40ab52f1001ffd94a671fe3e851649072ec9",
        "all12_coverage_index": "fd9719b40870d28a8d13fe03b130ad9e831edcf65b55561a810c67e9864f0f3a",
    },
    "C1": {
        "acceptance_record": "682ab4accf3fb66a2aa6f469d97ae5d3ee621216e31b0a2749658fc43f7c4b2d",
    },
    "W2": {
        "submitted_receipt": "c44cd00a7162d2f1fd32c97631981e24c70fc9faaa90499455819f5b85e0e421",
        "intake_record": "899cf12f53ae21c3ba27380568e05797d42b26c72f7dde173048d699c9225059",
        "archive_reference": "8d41810b5aa419d706def952800ab24e7224778fb9037da0847461fa65f9f96f",
        "author_delivery_status": "727e9bd17b077ba162e13ba877135cc6fbc6b30f83da0b34b3e20233f1cc885f",
        "independent_review": "6cc94635a4d1742a30e15b1d54e929db241f4278f1c83fb66b36f9b5c69ed978",
        "revision_decision": "5c5d022e30e6c79aca81b5cbdb95934c8c162814266bf1b4c3b8e804c8311452",
        "revision_checklist": "eedbe802fa62fd7bf94856e0e67396ebce71719681afb17f6fcc68f57711ff11",
        "revision_submission": "264799835c82c68343a6aa05a84507bb7dff6168ef72f57b278def444ac35e4a",
        "acceptance_record": "2d2a88ef646e3e6450cc5b45f73b255dd2dd65bac0bd41f907a67aec8db93ee0",
        "frozen_spec_index": "c35bd5d98e0b27b07b732c1c62e47afaaaf89f9d1fe814115b97a1631094b021",
        "closed_revision": "56ef67009c5bec3a6945a5ce73c5451684dedb78a84605a7d5fe514b28999637",
    },
    "C2": {
        "execution_handoff": "98ed9f8146a2d1dee7a2c405489d9c315f9efa5e198d35fcfe2ed6c5b96a3ab1",
        "accepted_spec_index": "c35bd5d98e0b27b07b732c1c62e47afaaaf89f9d1fe814115b97a1631094b021",
        "acceptance_record": "d2c92a6250fb90603e254c3dd951ae991bdf18f27a626ffa4ed38b694a0dc9d6",
        "archive_reference": "6319f48ddcd0b97baf3c4080c9cf25f32493051d528d391e255c8ed0dd7767c4",
    },
    "W3": {
        "execution_handoff": "8fdfa01e982a663d88bec3c8fb2eb00528b2e1539f43ea1a68b7523a9558aeba",
        "execution_window": "d996f4ea076de9805ab49deb7b4618fa4def8beb3b5794a9842ecc80549863bc",
        "execution_base_revision": "c2356069e9d1e79ca924378153cfbbfb4d4416b1f99d41a2940bfdb66c5319db",
        "execution_basis_decision": "735ed14827cba17e72178cdfe3ed84a10fcc49f5f61fd8b8289c9f4cedaf625a",
        "material_authoring": "7c787c16583cc8450746b316e4dce543e5bb2c887992327a7e6a8e21aa341c6e",
        "blind_review_status": "d147cdc8bef77c369d4b9f25f9e4610a3c6c0f40b8f59cc0a4ca01f4df73db57",
        "anonymization": "bc5cbfe415ad93d7ac21df7295017eda64caa5ee703cce3cd6b218b90083cbc2",
        "review_dispatch": "773e76bdeba0bc28edd3ff2dd36af0a4ad8d8ffe4e73e4a73913b00a39d5f6e5",
        "unblinding_checkpoint": "e235f42fbf44653fd4fd012cc9ecde14a9aabed0cec8bac17020617dd6ca169d",
        "revision_decision": "8fdfa01e982a663d88bec3c8fb2eb00528b2e1539f43ea1a68b7523a9558aeba",
        "professional_review": "29d33c7c5bef6ac97465b449fb695475d32765597f3457dd788f5614d92d6740",
        "engineering_stage1": "9a0a9063d66faf1297a017c859ee640a16ed4fe0909ff35c80a8279728d5ffe6",
        "targeted_revision": "04b2e9ced2d22d8a529b5f08752f8a3313d77c365ce0383c46b9313d8ad0da17",
    },
    "W4": {
        "execution_model_reference": "02acd3671b295802f63dc3cdf184c646fc8c61a4f2705370ae0a26d458e20787",
    },
    "M1": {
        "execution_model_reference": "02acd3671b295802f63dc3cdf184c646fc8c61a4f2705370ae0a26d458e20787",
    },
    "R1": {
        "execution_model_reference": "02acd3671b295802f63dc3cdf184c646fc8c61a4f2705370ae0a26d458e20787",
    },
}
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


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf8")


def _same_json(left, right):
    """Compare frozen JSON without Python's bool/int/float equality coercion."""
    return _canonical(left) == _canonical(right)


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
        restored = RESTORED_FIELD_SHA256.get(task_id, {})
        _keys(task, TASK_KEYS, restored)
        for key in task.keys() & restored.keys():
            require(sha256(_canonical(task[key])).hexdigest() == restored[key],
                    "Restored field differs from the reviewed historical value")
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


def w4_route_binding(tasks):
    return tasks["W4"].get("metadata", {}).get("route_b")


def validate_dependency_contract(base_tasks, tasks, base_authority, authority, authorization, projection, new_decisions):
    """Permit the single owner-approved W4 migration; freeze its recorded identity."""
    changed = {k for k, task in base_tasks.items() if not _same_json(task["depends_on"], tasks[k]["depends_on"])}
    before, after = w4_route_binding(base_tasks), w4_route_binding(tasks)
    approval = authorization.get("w4_dependency")
    if not changed:
        require(approval is None and _same_json(before, after), "W4 route approval changed without its dependency")
        return
    require(changed == {"W4"} and base_authority == authority == OWNER
            and base_tasks["W4"]["depends_on"] == ["W3"] and tasks["W4"]["depends_on"] == ["C2"],
            "Task dependency contract changed")
    require(before is None and base_tasks["W4"]["status"] == tasks["W4"]["status"] == "QUEUED"
            and base_tasks["W3"]["status"] == "REVISION" and base_tasks["C2"]["status"] == "ACCEPTED"
            and all(_same_json(old, tasks[k]) for k, old in base_tasks.items() if k != "W4")
            and authorization["transitions"] == [], "W4 dependency registration must preserve task dispositions")
    prior = base_tasks["W4"]
    updated = tasks["W4"]
    require(all(_same_json(prior.get(key), updated.get(key))
                for key in (prior.keys() | updated.keys()) - {"depends_on", "metadata", "next_action"})
            and _same_json(prior.get("metadata", {}),
                           {key: value for key, value in updated.get("metadata", {}).items() if key != "route_b"}),
            "W4 dependency registration must retain existing task fields")
    _keys(approval, (*W4_ROUTE_B, "approval_ref", "approval_sha256"))
    _reference(approval["approval_ref"])
    archived = {PurePosixPath(path).parent for path in (W4_ROUTE_B_CONTRACT, W4_ROUTE_B_DECISION)}
    approval_path = PurePosixPath(approval["approval_ref"])
    require(_hash(approval["approval_sha256"]) and not archived.intersection((*approval_path.parents, approval_path))
            and approval["approval_sha256"] not in {W4_ROUTE_B["d1_sha256"], W4_ROUTE_B["contract_sha256"]}
            and all(approval[key] == value for key, value in W4_ROUTE_B.items()),
            "W4 dependency approval must bind the exact D1 and contract evidence")
    decision = new_decisions.get(projection["decision_id"])
    require(decision is not None and decision["authority"] == "USER_OWNER" and decision["affected_tasks"] == ["W4"]
            and decision.get("source") == approval["approval_ref"], "W4 dependency registration lacks its owner decision")
    require(_same_json(after, {**W4_ROUTE_B, "approval_decision": projection["decision_id"],
                              "approval_sha256": approval["approval_sha256"]}),
            "W4 route evidence is not retained in the state")


def validate_w4_readiness(authorization, transition, decisions, new_decisions, tasks):
    readiness = authorization.get("w4_readiness")
    _keys(readiness, ("contract_sha256", "readiness_record_sha256", *W4_READINESS_PROOFS, "blind_review_sha256"))
    decision = decisions.get(transition["decision_id"])
    require(tasks["W4"]["status"] == "READY" and transition["decision_id"] in new_decisions
            and decision is not None and decision["authority"] == "USER_OWNER"
            and decision.get("source") == transition["record_ref"], "W4 readiness requires a separate owner decision")
    require(readiness["contract_sha256"] == w4_route_binding(tasks)["contract_sha256"]
            and readiness["readiness_record_sha256"] == transition["record_sha256"]
            and all(_hash(readiness[key]) for key in W4_READINESS_PROOFS),
            "W4 readiness must bind the approved contract and its practical evidence")
    reviews = readiness["blind_review_sha256"]
    require(isinstance(reviews, list) and len(reviews) == 2 and all(_hash(item) for item in reviews)
            and reviews[0] != reviews[1], "W4 readiness requires two distinct blind review evidence identities")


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
                        trusted_projection_raw=None, authorization_raw=None, authorization_sha256=None,
                        candidate_sha=None, now=None, verified_delegation=False):
    """Validate independently authorized advancement from a trusted base snapshot.

    The caller supplies trust: use protected verifier Git objects and an externally
    registered authorization digest, never values selected by the candidate. A
    missing projection in the original Git base is supported only for its pinned
    Revision 24 state bytes. Without a trusted base, only that snapshot can pass.
    Owner authorizations also name the exact candidate commit they approve; the
    trusted caller passes the commit it actually assembled as ``candidate_sha``.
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
        require(not verified_delegation, "Delegation must consume an actual state revision")
        require(_same_json(projection, base_projection), "Unchanged state must retain its trusted source binding")
        return result
    require(state["state_revision"] > base["state_revision"], "Changed state must increase the revision")
    require(_same_json(state["decisions"][:len(base["decisions"])], base["decisions"])
            and len(state["decisions"]) >= len(base["decisions"]), "Decision history must remain an unchanged prefix")
    require(_same_json(state["evidence_results"][:len(base["evidence_results"])], base["evidence_results"]),
            "Historical evidence must remain an unchanged prefix")
    if not verified_delegation:
        new_evidence = state["evidence_results"][len(base["evidence_results"]):]
        require(not any(isinstance(row, dict) and row.get("schema") == "E1_DELEGATED_STATE_EVIDENCE_V1"
                        for row in new_evidence), "Delegated evidence requires verified delegation")
        require(not any(row["authority"] == "USER_DELEGATED_REVIEW"
                        for row in state["decisions"][len(base["decisions"]):]),
                "Delegated decision requires verified delegation")
    require(_same_json(state["commander_handoffs"][:len(base["commander_handoffs"])], base["commander_handoffs"]),
            "Commander handoff history must remain an unchanged prefix")
    require(_same_json(state["baseline"], base["baseline"]), "Historical baseline changed")
    tasks = {t["task_id"]: t for t in state["tasks"]}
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
    if verified_delegation:
        _keys(authorization, common + ("candidate_sha",))
        require(base_authority == authority == OWNER
                and authorization["schema"] == "E1_STATE_DERIVED_DELEGATION_V1" and authorization["authority"] == OWNER
                and isinstance(candidate_sha, str) and re.fullmatch(r"[0-9a-f]{40}", candidate_sha)
                and authorization["candidate_sha"] == candidate_sha, "Invalid verified delegation binding")
        result["scope"] = "DELEGATED_PROJECTION"
    elif authority == OWNER:
        _keys(authorization, common + ("issued_at", "expires_at", "cutover", "user_instruction", "candidate_sha"),
              ("w4_dependency", "w4_readiness"))
        require(authorization["schema"] == "E1_STATE_AUTHORIZATION_V2" and authorization["authority"] == OWNER,
                "Invalid state authorization")
        require(authorization["cutover"] is (base_authority != OWNER), "Cutover flag does not match the authority change")
        require(isinstance(authorization["user_instruction"], str) and authorization["user_instruction"].strip(),
                "Owner authorization must quote the user instruction")
        validate_validity(authorization, now)
        require(isinstance(candidate_sha, str) and re.fullmatch(r"[0-9a-f]{40}", candidate_sha) is not None
                and authorization["candidate_sha"] == candidate_sha,
                "Owner authorization does not approve this exact candidate commit")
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
    new_decisions = {d["decision_id"]: d for d in state["decisions"][len(base["decisions"]):]}
    transitions = authorization["transitions"]
    require(isinstance(transitions, list), "Invalid transition records")
    validate_dependency_contract(base_tasks, tasks, base_authority, authority, authorization, projection, new_decisions)
    if "w4_dependency" in authorization:
        changed_fields = {key for key in state.keys() | base.keys() if not _same_json(state.get(key), base.get(key))}
        require(len(new_decisions) == 1 and changed_fields <= {"state_revision", "updated_at", "tasks", "decisions"},
                "W4 dependency registration cannot mix another disposition or dispatch tasks")
    current = {k: task["status"] for k, task in base_tasks.items()}
    used_w4_readiness = False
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
        if task_id == "W4" and end == "READY" and w4_route_binding(tasks) is not None:
            validate_w4_readiness(authorization, transition, decisions, new_decisions, tasks)
            used_w4_readiness = True
        if end in ("ACCEPTED", "REVISION"):
            require(transition["decision_id"] in new_decisions, "Disposition requires a new commander decision")
            allowed = {"USER_DELEGATED_REVIEW"} if verified_delegation else DISPOSITION_AUTHORITIES[authority]
            require(decision["authority"] in allowed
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
    require(used_w4_readiness == ("w4_readiness" in authorization), "Unused W4 readiness approval")
    return result
