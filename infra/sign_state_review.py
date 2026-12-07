"""Sign an archived stage verdict on the independent reviewer's enrolled host."""
import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

if __package__:
    from .state_delegation import CRITERIA, MODELS, REVIEW, _canonical, _read, permitted, require, required_verdict
else:
    from state_delegation import CRITERIA, MODELS, REVIEW, _canonical, _read, permitted, require, required_verdict


def make_payload(intent, receipt_raw, report_raw, now):
    receipt, report = _read(receipt_raw), _read(report_raw)
    claimed = report.pop("report_sha256")
    require(claimed == receipt.get("report_sha256") == sha256(_canonical(report)).hexdigest(),
            "Review report does not bind the original receipt")
    require(all(k in receipt and receipt[k] == report.get(k) for k in
                ("status", "candidate_sha256", "request_sha256", "request_id", "reviewer", "conclusion_scope")),
            "Review receipt fields differ from the archived report")
    stage, action = intent["stage"], intent["action"]
    require(permitted(stage, action), "Signing intent asks for a reserved action")
    review_stage = "E1.issue12." + stage
    if action != "CHECKPOINT":
        review_stage += "." + action.replace(">", "-")
    verdict = required_verdict(action)
    require(receipt["status"] == verdict and receipt["conclusion_scope"] ==
            {"level": "stage", "stage": review_stage, "stage_status": verdict},
            "Target stage lacks the independent verdict required for this action")
    reviewed = report["identity"]
    require(reviewed.get("kind") == "git_commit" and reviewed.get("commit") == intent["candidate_sha"]
            and report["project"] == intent["review_project"], "Review was not against the exact Git candidate")
    coverage = report["coverage"]["read_files"]
    require({"03_STATE.json", "infra/state_projection.json", *CRITERIA} <= set(coverage),
            "Review must actually read the state, projection and frozen criteria")
    model = report["peer_metadata"]["observed_model"]
    require(model in MODELS and model == receipt["observed_peer_model"]
            and receipt["requested_peer_profile"] == {"model": model, "effort": "medium"}
            and receipt.get("observed_peer_effort") in (None, "medium"),
            "Reviewer did not use the required model and medium profile")
    require(bool(report["peer_metadata"].get("session_id"))
            and report.get("caller") != receipt["reviewer"], "Review host identity is not independently recorded")
    completed = datetime.fromisoformat(report["finished_at"])
    require(completed.tzinfo is not None and completed <= now, "The review must already have been completed")
    keys = ("grant_sha256", "base_sha", "candidate_sha", "state_sha256", "projection_sha256",
            "stage", "action", "reviewer_id", "transition")
    proof = {"w3": intent["w3"]} if "w3" in intent else {}
    return {**{k: intent[k] for k in keys}, **proof, "schema": REVIEW, "model": model, "effort": "medium", "verdict": verdict,
            "reviewed_at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "receipt_sha256": sha256(receipt_raw).hexdigest(), "report_sha256": claimed}


def sign_payload(payload, key):
    raw = _canonical(payload)
    # Ed25519 is a one-shot operation. OpenSSL needs a seekable message file.
    with NamedTemporaryFile(prefix="e1-delegation-message-") as message:
        message.write(raw)
        message.flush()
        result = subprocess.run(["/usr/bin/openssl", "pkeyutl", "-sign", "-inkey", str(key),
                                 "-rawin", "-in", message.name],
                                capture_output=True, check=True, timeout=10)
    return _canonical({"payload": payload, "signature": base64.b64encode(result.stdout).decode("ascii")})


def check_candidate(project, intent):
    candidate = intent["candidate_sha"]
    require(isinstance(candidate, str) and re.fullmatch(r"[a-f0-9]{40}", candidate)
            and str(project.resolve()) == intent["review_project"], "Invalid review checkout or commit")
    for path, key in (("03_STATE.json", "state_sha256"), ("infra/state_projection.json", "projection_sha256")):
        value = subprocess.check_output(["git", "-C", str(project), "show", f"{candidate}:{path}"], timeout=10)
        require(sha256(value).hexdigest() == intent[key], "Signing intent does not match the reviewed Git tree")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("intent", "receipt", "report", "key", "project", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    try:
        intent = _read(args.intent.read_bytes())
        check_candidate(args.project, intent)
        payload = make_payload(intent, args.receipt.read_bytes(), args.report.read_bytes(), datetime.now(timezone.utc))
        envelope = sign_payload(payload, args.key)
        with args.output.open("xb") as out:
            out.write(envelope)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Delegated review was not signed: {error}\n")


if __name__ == "__main__":
    main()
