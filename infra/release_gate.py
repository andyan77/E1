"""Authorize an exact main commit for formal publishing without interpreting evidence."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen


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


def main():
    tag=os.environ["E1_RELEASE_TAG"]
    sha=os.environ["GITHUB_SHA"]
    anchor=os.environ.get("E1_CONTROLLER_AUTHORIZATION_SHA256","")
    raw=os.environ.get("E1_CONTROLLER_AUTHORIZATION","").encode("utf8")
    require(re.fullmatch(r"e1-v[0-9]+\.[0-9]+\.[0-9]+",tag),"Version tag syntax")
    require(os.environ["GITHUB_REF"]=="refs/heads/main","Formal release only runs on main")
    require(anchor and sha256(raw).hexdigest()==anchor,"No independently registered CTRL-E1-003 authorization for this release")
    record=json.loads(raw)
    state=json.loads(Path("03_STATE.json").read_bytes())
    require(record["authority"]=="CTRL-E1-003" and record["status"]=="FORMAL_RELEASE_AUTHORIZED"
            and record["decision_id"] and record["release_tag"]==tag and record["commit_sha"]==sha
            and record["state_revision"]==state["state_revision"] and record["semantic_version"]==state["semantic_version"],
            "Authorization is out of scope")
    require(all(re.fullmatch(r"[0-9a-f]{64}",record[k]) for k in (
        "professional_acceptance_sha256","verified_results_sha256","release_bundle_manifest_sha256")),
        "Missing bound professional acceptance, experiments or release manifest")
    receipt_raw=Path("infra/formal_release_receipt.json").read_bytes()
    receipt=json.loads(receipt_raw)
    require(sha256(receipt_raw).hexdigest()==record["release_bundle_manifest_sha256"]
            and receipt["state_revision"]==state["state_revision"] and receipt["release_tag"]==tag
            and receipt["professional_acceptance_sha256"]==record["professional_acceptance_sha256"]
            and receipt["verified_results_sha256"]==record["verified_results_sha256"],
            "Checked-in release receipt does not bind the authorized evidence")
    require(all(t["status"]=="ACCEPTED" for t in state["tasks"] if t["task_id"] in ("W3","W4","M1","R1")),
            "Release scope has open professional or integration tasks")
    branch=api("branches/main")
    require(branch["protected"] and branch["commit"]["sha"]==sha,"Protected exact main head required")
    runs=api("actions/workflows/engineering.yml/runs",{"branch":"main","head_sha":sha,"event":"push","status":"success"})
    require(any(r["head_sha"]==sha and r["conclusion"]=="success" and r["head_branch"]=="main"
                for r in runs["workflow_runs"]),"Engineering checks did not pass on the exact main commit")
    statuses=api(f"commits/{sha}/statuses")
    trusted=next((s for s in statuses if s["context"]=="E1 Trusted Regression"),None)
    require(trusted and trusted["state"]=="success" and trusted["creator"]["login"]=="github-actions[bot]",
            "Trusted regression did not pass on the exact protected main head")
    print("G5 authorization and exact-commit engineering verification are bound")


if __name__=="__main__":
    try:
        main()
    except (OSError,KeyError,ValueError,TypeError) as err:
        print(f"G5 denied: {err}",file=sys.stderr)
        raise SystemExit(1)
