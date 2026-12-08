"""Consume a reviewed state-only PR through the existing GitHub merge authority."""
import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from .state_delegation import REPOSITORY, _instant
    from .trusted_workspace import PROJECTION, STATE, assemble, git, require
else:
    from state_delegation import REPOSITORY, _instant
    from trusted_workspace import PROJECTION, STATE, assemble, git, require

API = f"repos/{REPOSITORY}"
ACTIVE_VARIABLE = f"{API}/actions/variables/E1_STATE_DELEGATION_GRANT_SHA256"


def github(route, *args):
    response = subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", route, *args], timeout=25)
    return json.loads(response)


def check_remote(api, pr, run_id, local_base):
    base = api(f"{API}/git/ref/heads/main")["object"]["sha"]
    require(base == local_base, "Run the merge consumer from the exact protected-main checkout")
    protection = api(f"{API}/branches/main/protection")
    checks = protection["required_status_checks"]
    contexts = {item["context"]: item["app_id"] for item in checks["checks"]}
    require(checks["strict"] is True and protection["enforce_admins"]["enabled"] is True
            and contexts.get("E1 Engineering Gate") == contexts.get("E1 Trusted Regression") == 15368,
            "Existing protected-main gate is not enforced")

    pull = api(f"{API}/pulls/{pr}")
    require(pull["state"] == "open" and pull["base"]["ref"] == "main" and not pull["draft"],
            "Delegated merge requires an open non-draft PR to main")
    require(pull["base"]["repo"]["full_name"] == REPOSITORY, "Delegated PR belongs to another repository")
    head = pull["head"]["sha"]
    run = api(f"{API}/actions/runs/{run_id}")
    require(run["event"] == "workflow_dispatch" and run["head_branch"] == "main" and run["head_sha"] == base
            and run["path"] == ".github/workflows/trusted-regression.yml"
            and run["display_title"] == f"E1 Trusted Regression {head}"
            and run["conclusion"] == "success", "Run is not a successful protected-main trusted workflow")
    return base, head, run["html_url"]


def consume(project, pr, run_id, grant, review, *, execute=False, api=github):
    require(not git(project, "status", "--porcelain", "--untracked-files=no"),
            "Protected-main merge checkout must be clean")
    local_base = git(project, "rev-parse", "HEAD").decode().strip()
    base, head, run_url = check_remote(api, pr, run_id, local_base)
    registered = api(ACTIVE_VARIABLE)["value"]
    try:
        git(project, "cat-file", "-e", head + "^{commit}")
    except subprocess.CalledProcessError:
        git(project, "fetch", "--no-tags", "origin", head)
    with TemporaryDirectory(prefix="e1-delegated-merge-") as folder:
        checked = assemble(project, head, base, Path(folder) / "snapshot",
                           delegation_grant_raw=grant, delegation_grant_sha256=registered,
                           delegation_review_raw=review)
    decision = checked["state_verification"]
    proof = decision["delegation"]
    expected = f"delegated {registered}:{proof['review_sha256']}"
    statuses = api(f"{API}/commits/{head}/statuses")
    trusted = next((row for row in statuses if row["context"] == "E1 Trusted Regression"), {})
    require(trusted.get("state") == "success" and trusted.get("target_url") == run_url
            and trusted.get("description") == expected and trusted.get("creator", {}).get("login") == "github-actions[bot]",
            "The current exact-head status did not verify this same mandate and review")
    receipt = {"scope": "DELEGATED_STATE_PR", "base": base, "candidate": head, "pr": pr, "trusted_run": run_id,
               "revision": decision["state_revision"], "delegation": proof, "status": "PREFLIGHT_PASS"}
    if not execute:
        return receipt
    require(api(f"{API}/git/ref/heads/main")["object"]["sha"] == base
            and api(ACTIVE_VARIABLE)["value"] == registered
            and datetime.now(timezone.utc) < _instant(proof["expires_at"]),
            "Protected base, current mandate or validity changed before merge")
    merged = api(f"{API}/pulls/{pr}/merge", "--method", "PUT", "-f", f"sha={head}", "-f", "merge_method=merge")
    require(merged.get("merged") is True, "Merge was not confirmed; reconcile the PR before retry")
    latest = api(f"{API}/pulls/{pr}")
    merge_sha = latest.get("merge_commit_sha")
    require(latest.get("merged") is True and latest["head"]["sha"] == head and merge_sha == merged.get("sha")
            and _instant(proof["reviewed_at"]) <= _instant(latest.get("merged_at")) < _instant(proof["expires_at"]),
            "Merged result needs D032 reconciliation")
    commit = api(f"{API}/commits/{merge_sha}")
    require([item["sha"] for item in commit["parents"]] == [base, head], "Merge parents need D032 reconciliation")
    for path in (STATE, PROJECTION):
        expected_hash = sha256(git(project, "show", f"{head}:{path}")).hexdigest()
        actual = api(f"{API}/contents/{path}?ref={merge_sha}")
        require(actual.get("encoding") == "base64" and sha256(base64.b64decode(actual["content"])).hexdigest() == expected_hash,
                "Merged state bytes need D032 reconciliation")
    require(api(f"{API}/compare/{merge_sha}...main")["status"] in ("identical", "ahead"),
            "Merged state is not visible on protected main")
    return {**receipt, "status": "MERGED_VERIFIED", "merge_sha": merge_sha, "merged_at": latest["merged_at"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--trusted-run", type=int, required=True)
    parser.add_argument("--grant", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        require(args.pr > 0 and args.trusted_run > 0, "Positive PR and trusted run numbers are required")
        require(args.project.resolve() == Path(__file__).resolve().parents[1],
                "Use the merge entrypoint from the protected checkout itself")
        receipt = consume(args.project, args.pr, args.trusted_run, args.grant.read_bytes(),
                          args.review.read_bytes(), execute=args.execute)
        print(json.dumps(receipt, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Delegated merge not confirmed: {error}\n")


if __name__ == "__main__":
    main()
