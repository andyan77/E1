"""Authorize an exact main commit for formal publishing without interpreting evidence."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import integrity_tree  # noqa: E402
from state_validation import OWNER, PUBLISHERS, _hash, _read, validate_validity  # noqa: E402


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def api(relative, params=None):
    host=os.environ["GITHUB_API_URL"]
    repo=os.environ["GITHUB_REPOSITORY"]
    url=f"{host}/repos/{repo}/{relative}"
    if params:
        url+="?"+urlencode(params)
    with urlopen(Request(url,headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],
                                     "Accept":"application/vnd.github+json"}),timeout=20) as result:
        return json.load(result)


ISSUE12_DELIVERIES = {"G0", "G1.1", "G1.2", "G2", "G3", "G4", "G5", "GR"}
# Stable identifiers for the eight capabilities in JF-1.0 F03, separate from
# the acceptance scopes above. Each value gives its final evidence consumer.
F03_EVIDENCE_SCOPES = {
    "perception": "G2",
    "professional_understanding": "G1.2",
    "excellence_discrimination": "G2",
    "whole_part_tradeoffs": "G2",
    "diagnosis_and_causality": "G3",
    "openness_and_transfer": "G4",
    "reliability": "G2",
    "development_and_foresight": "G3",
}


def function_inventory_digest(files):
    canonical = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf8")).hexdigest()


def validate_issue12_acceptance(matrix, professional_receipt_sha256, tracked_files):
    """Check coverage and evidence identities carried by the owner-bound receipt."""
    require(isinstance(matrix, dict) and matrix.get("schema") == "E1_ISSUE12_ACCEPTANCE_V1",
            "Owner release requires the Issue #12 final acceptance matrix")
    require(all(_hash(matrix.get(name)) for name in ("function_manifest_sha256", "integration_evidence_sha256")),
            "Issue #12 matrix must bind the function and its integrated use")
    function_files = matrix.get("function_files")
    require(isinstance(function_files, dict) and function_files
            and all(_hash(digest) and tracked_files.get(path) == digest
                    for path, digest in function_files.items()),
            "Function inventory must match files in the release commit")
    require(function_inventory_digest(function_files) == matrix["function_manifest_sha256"],
            "Function manifest digest does not match its verified inventory")
    deliveries = matrix.get("deliveries")
    require(isinstance(deliveries, dict) and deliveries.keys() == ISSUE12_DELIVERIES,
            "Every Issue #12 delivery must appear exactly once")
    receipts = set()
    for scope, record in deliveries.items():
        require(isinstance(record, dict) and record.get("verdict") == "PASS"
                and _hash(record.get("subject_sha256")) and _hash(record.get("receipt_sha256")),
                f"Issue #12 delivery {scope} lacks a passing independent receipt or exact subject")
        receipts.add(record["receipt_sha256"])
    require(len(receipts) == len(ISSUE12_DELIVERIES), "Issue #12 delivery receipts cannot stand in for other scopes")
    require(deliveries["G5"]["subject_sha256"] == matrix["function_manifest_sha256"],
            "G5 must independently accept the exact function in the final matrix")
    require(deliveries["G5"]["receipt_sha256"] == professional_receipt_sha256,
            "G5 must use the exact professional receipt authorized for release")
    capabilities = matrix.get("capabilities")
    require(isinstance(capabilities, dict) and capabilities.keys() == F03_EVIDENCE_SCOPES.keys(),
            "Every JF-1.0 F03 capability must appear exactly once")
    for capability, scope in F03_EVIDENCE_SCOPES.items():
        record = capabilities[capability]
        require(isinstance(record, dict) and record.get("verdict") == "PASS" and record.get("scope") == scope
                and _hash(record.get("evidence_sha256"))
                and record.get("receipt_sha256") == deliveries[scope]["receipt_sha256"],
                f"JF-1.0 capability {capability} lacks passing evidence in the required scope")


def validate_authorization(*, tag, sha, ref, raw, anchor, state, receipt_raw, tracked_files, authority=OWNER, now=None):
    """Check local bindings; callers supply an independently registered anchor.

    This function has no publishing or network side effects, so the allow path
    can be exercised using explicitly synthetic fixtures without authorizing a
    production release.
    """
    require(re.fullmatch(r"e1-v[0-9]+\.[0-9]+\.[0-9]+",tag),"Version tag syntax")
    require(re.fullmatch(r"[0-9a-f]{40}",sha),"Exact commit SHA required")
    require(ref=="refs/heads/main","Formal release only runs on main")
    require(PUBLISHERS.get(authority) == ("GITHUB_MAIN", True), "No GitHub publishing authority")
    require(anchor and sha256(raw).hexdigest()==anchor,"No independently registered release authorization")
    record=_read(raw)
    validate_validity(record, now)
    require(isinstance(record.get("user_instruction"), str) and record["user_instruction"].strip(),
            "Owner release authorization must quote the user instruction")
    require(record["authority"]==authority and record["status"]=="FORMAL_RELEASE_AUTHORIZED"
            and record["decision_id"] and record["release_tag"]==tag and record["commit_sha"]==sha
            and record["state_revision"]==state["state_revision"] and record["semantic_version"]==state["semantic_version"],
            "Authorization is out of scope")
    require(all(re.fullmatch(r"[0-9a-f]{64}",record[k]) for k in (
        "professional_acceptance_sha256","verified_results_sha256","release_bundle_manifest_sha256")),
        "Missing bound professional acceptance, experiments or release manifest")
    receipt=_read(receipt_raw)
    require(sha256(receipt_raw).hexdigest()==record["release_bundle_manifest_sha256"]
            and receipt["state_revision"]==state["state_revision"] and receipt["release_tag"]==tag
            and receipt["professional_acceptance_sha256"]==record["professional_acceptance_sha256"]
            and receipt["verified_results_sha256"]==record["verified_results_sha256"],
            "Checked-in release receipt does not bind the authorized evidence")
    task_ids=[t["task_id"] for t in state["tasks"]]
    tasks={t["task_id"]:t for t in state["tasks"]}
    scope={"W3","W4","M1","R1"}
    require(len(task_ids)==len(set(task_ids)) and scope<=tasks.keys(),"Incomplete or duplicate release task scope")
    require(all(tasks[k]["status"]=="ACCEPTED" for k in scope),
            "Release scope has open professional or integration tasks")
    validate_issue12_acceptance(receipt.get("issue12_acceptance"), record["professional_acceptance_sha256"], tracked_files)
    return record


def validate_remote(sha, branch, runs, statuses, trusted_run):
    """Check live protected-head and CI observations for the same commit."""
    require(branch["protected"] and branch["commit"]["sha"]==sha,"Protected exact main head required")
    # GitHub lists newest runs first. Do not prefilter to success: an older
    # green attempt must not conceal a newer failed or unfinished check.
    engineering=next((r for r in runs["workflow_runs"] if r["head_sha"]==sha
                      and r["head_branch"]=="main" and r.get("event")=="push"),None)
    require(engineering and engineering["status"]=="completed" and engineering["conclusion"]=="success",
            "Engineering checks did not pass on the exact main commit")
    trusted=next((s for s in statuses if s["context"]=="E1 Trusted Regression"),None)
    require(trusted and trusted["state"]=="success" and trusted["creator"]["login"]=="github-actions[bot]",
            "Trusted regression did not pass on the exact protected main head")
    require(trusted_run["html_url"]==trusted["target_url"]
            and trusted_run["path"]==".github/workflows/trusted-regression.yml"
            and trusted_run["display_title"]=="E1 Trusted Regression "+sha
            and trusted_run["head_sha"]==sha and trusted_run["head_branch"]=="main"
            and trusted_run["event"]=="workflow_dispatch" and trusted_run["status"]=="completed"
            and trusted_run["conclusion"]=="success", "Trusted status does not bind a successful trusted workflow run")


def main():
    tag=os.environ["E1_RELEASE_TAG"]
    sha=os.environ["GITHUB_SHA"]
    raw=os.environ.get("E1_CONTROLLER_AUTHORIZATION","").encode("utf8")
    anchor=os.environ.get("E1_CONTROLLER_AUTHORIZATION_SHA256","")
    # Reject absent authorization before trying to read a not-yet-issued receipt.
    require(anchor and sha256(raw).hexdigest()==anchor,"No independently registered release authorization")
    authority=json.loads(Path("infra/state_projection.json").read_bytes())["authority"]
    integrity_tree()
    files = json.loads(Path("MANIFEST.json").read_bytes())["files"]
    validate_authorization(tag=tag,sha=sha,ref=os.environ["GITHUB_REF"],raw=raw,anchor=anchor,
                           state=json.loads(Path("03_STATE.json").read_bytes()),
                           receipt_raw=Path("infra/formal_release_receipt.json").read_bytes(),
                           tracked_files={row["path"]: row["sha256"] for row in files}, authority=authority)
    statuses=api(f"commits/{sha}/statuses", {"per_page":100})
    trusted=next((s for s in statuses if s["context"]=="E1 Trusted Regression"),None)
    prefix=os.environ["GITHUB_SERVER_URL"]+"/"+os.environ["GITHUB_REPOSITORY"]+"/actions/runs/"
    target=trusted.get("target_url","") if trusted else ""
    require(isinstance(target,str) and target.startswith(prefix)
            and re.fullmatch(r"[0-9]+",target[len(prefix):]), "Trusted status has no bound repository workflow run")
    validate_remote(sha, api("branches/main"),
                    api("actions/workflows/engineering.yml/runs",{"branch":"main","head_sha":sha,"event":"push","per_page":100}),
                    statuses, api("actions/runs/"+target[len(prefix):]))
    print("G5 authorization and exact-commit engineering verification are bound")


if __name__=="__main__":
    try:
        main()
    except (OSError,KeyError,ValueError,TypeError) as err:
        print(f"G5 denied: {err}",file=sys.stderr)
        raise SystemExit(1)
