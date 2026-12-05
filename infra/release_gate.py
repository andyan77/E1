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
from state_validation import AUTHORITY, OWNER, PUBLISHERS, validate_validity  # noqa: E402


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


def validate_authorization(*, tag, sha, ref, raw, anchor, state, receipt_raw, authority=AUTHORITY, now=None):
    """Check local bindings; callers supply an independently registered anchor.

    This function has no publishing or network side effects, so the allow path
    can be exercised using explicitly synthetic fixtures without authorizing a
    production release.
    """
    require(re.fullmatch(r"e1-v[0-9]+\.[0-9]+\.[0-9]+",tag),"Version tag syntax")
    require(re.fullmatch(r"[0-9a-f]{40}",sha),"Exact commit SHA required")
    require(ref=="refs/heads/main","Formal release only runs on main")
    require(authority in PUBLISHERS,"Unknown release authority")
    require(anchor and sha256(raw).hexdigest()==anchor,"No independently registered release authorization")
    record=json.loads(raw)
    if authority==OWNER:
        validate_validity(record, now)
        require(isinstance(record.get("user_instruction"),str) and record["user_instruction"].strip(),
                "Owner release authorization must quote the user instruction")
    require(record["authority"]==authority and record["status"]=="FORMAL_RELEASE_AUTHORIZED"
            and record["decision_id"] and record["release_tag"]==tag and record["commit_sha"]==sha
            and record["state_revision"]==state["state_revision"] and record["semantic_version"]==state["semantic_version"],
            "Authorization is out of scope")
    require(all(re.fullmatch(r"[0-9a-f]{64}",record[k]) for k in (
        "professional_acceptance_sha256","verified_results_sha256","release_bundle_manifest_sha256")),
        "Missing bound professional acceptance, experiments or release manifest")
    receipt=json.loads(receipt_raw)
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
    validate_authorization(tag=tag,sha=sha,ref=os.environ["GITHUB_REF"],raw=raw,anchor=anchor,
                           state=json.loads(Path("03_STATE.json").read_bytes()),
                           receipt_raw=Path("infra/formal_release_receipt.json").read_bytes(),authority=authority)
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
