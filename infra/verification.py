"""Run trusted Python assertions against a candidate CLI and bind their evidence.

The caller supplies the approved module registration and commit identities. CI
mounts that registration, this harness and its checkers read-only; only runtime
source paths come from the candidate. Reports are created by this process, never
accepted from the candidate. The existing delivery receipt can reference them
through ``checks`` and ``evidence_refs``.
"""
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import signal
import subprocess
import sys
import uuid


SCHEMA = "E1_MODULE_VERIFICATION_V1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def safe_path(root, relative):
    """Resolve an exact repository/evidence path without following links."""
    require(isinstance(relative, str) and relative, "Missing bound path")
    name = PurePosixPath(relative)
    require(not name.is_absolute() and name.as_posix() == relative
            and ".." not in name.parts and "\\" not in relative,
            "Invalid bound path")
    root = Path(root).resolve()
    path = root.joinpath(*name.parts)
    require(path != root and path.resolve().is_relative_to(root)
            and not any(p.is_symlink() for p in (path, *path.parents)
                        if p == root or root in p.parents), "Unbound path or symlink")
    return path


def file_record(path, root):
    require(path.is_file() and not path.is_symlink(), "Missing evidence file")
    return {"path": path.relative_to(root).as_posix(),
            "sha256": digest(path), "bytes": path.stat().st_size}


def source_inventory(root, paths):
    require(isinstance(paths, list) and paths and len(paths) == len(set(paths)),
            "Missing or duplicate source paths")
    root = Path(root).resolve()
    files = {}
    for name in paths:
        path = safe_path(root, name)
        require(path.exists(), "Required module source is absent")
        entries = sorted(path.rglob("*")) if path.is_dir() else [path]
        count = 0
        for entry in entries:
            require(not entry.is_symlink(), "Linked candidate source")
            if entry.is_dir():
                continue
            require(entry.is_file(), "Unsupported candidate source")
            record = file_record(entry, root)
            files[record["path"]] = record
            count += 1
        require(count > 0, "Required module source is empty")
    return [files[key] for key in sorted(files)]


def contract_bindings(module, trusted_root):
    refs = module.get("contract_refs")
    require(isinstance(refs, list) and refs, "Module has no frozen contracts")
    result = []
    for ref in refs:
        path = safe_path(trusted_root, ref["path"])
        clauses = ref.get("clauses")
        require(isinstance(clauses, list) and clauses
                and all(isinstance(c, str) and c for c in clauses)
                and len(clauses) == len(set(clauses)), "Missing or duplicate contract clauses")
        record = file_record(path, Path(trusted_root).resolve())
        require(record["sha256"] == ref.get("sha256"), "Frozen contract hash mismatch")
        content = path.read_text(encoding="utf8")
        require(all(clause in content for clause in clauses), "Contract clause is absent")
        result.append({**record, "clauses": clauses})
    require(len({r["path"] for r in result}) == len(result), "Duplicate contract path")
    return result


def configuration(module, trusted_root):
    require(re.fullmatch(r"[A-Za-z0-9_.-]+", module.get("module_id", "")), "Invalid module ID")
    config = module.get("verification") or {}
    required = config.get("required_assertions")
    require(isinstance(required, list) and required
            and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", x) for x in required)
            and len(required) == len(set(required)), "No unique mandatory assertion IDs")
    entry = config.get("entrypoint", "")
    require(entry.startswith("infra/checks/"), "Checker must come from trusted infra/checks")
    checker = safe_path(trusted_root, entry)
    require(checker.is_file(), "Trusted checker is absent")
    seconds = config.get("timeout_seconds", 15)
    require(type(seconds) in (int, float) and math.isfinite(seconds) and seconds > 0,
            "Invalid verification timeout")
    return required, checker, seconds


def verifier_files(checker, trusted_root):
    root = Path(trusted_root).resolve()
    return [file_record(safe_path(root, "infra/verification.py"), root),
            file_record(checker, root)]


class Context:
    """Small execution helper for trusted, ordinary Python check functions."""

    def __init__(self, candidate_root, trusted_root, directory, contracts, timeout):
        self.candidate_root = Path(candidate_root).resolve()
        self.trusted_root = Path(trusted_root).resolve()
        self.directory = directory
        self.clauses = {clause for ref in contracts for clause in ref["clauses"]}
        self.timeout = timeout
        self.assertions = []
        self.inputs = []

    def fixture(self, name, value):
        path = safe_path(self.directory, "fixtures/" + name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        self.inputs.append(file_record(path, self.directory))
        return path

    def run_case(self, assertion_id, clauses, request, command, cwd, expected_exit, check):
        """Run a CLI; ``command(request_path)`` and ``check(JSON)`` are trusted code."""
        require(re.fullmatch(r"[A-Za-z0-9_.-]+", assertion_id), "Invalid assertion ID")
        require(assertion_id not in {x["assertion_id"] for x in self.assertions}, "Duplicate assertion ID")
        require(clauses and set(clauses) <= self.clauses, "Assertion has no bound contract clause")
        case = self.directory / "cases" / assertion_id
        case.mkdir(parents=True, exist_ok=False)
        request_path = case / "input.json"
        request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        input_record = file_record(request_path, self.directory)
        args = [str(arg) for arg in command(request_path)]
        # Do not forward tokens, Python import overrides, or caller credentials.
        env = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8",
               "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        stdout, stderr, code, reason = b"", b"", None, None
        try:
            with subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, start_new_session=os.name == "posix") as process:
                try:
                    stdout, stderr = process.communicate(timeout=self.timeout)
                    code = process.returncode
                except subprocess.TimeoutExpired:
                    if os.name == "posix":
                        os.killpg(process.pid, signal.SIGKILL)
                    else:
                        process.kill()
                    stdout, stderr = process.communicate()
                    reason = "TIMEOUT"
            if not reason and code != expected_exit:
                reason = "EXIT_CODE_MISMATCH"
            elif not reason:
                actual = json.loads(stdout)
                if check(actual) is not True:
                    reason = "BEHAVIOR_ASSERTION_FAILED"
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            reason = "INVALID_OUTPUT_OR_EXECUTION"
        (case / "stdout.json").write_bytes(stdout)
        (case / "stderr.txt").write_bytes(stderr)
        self.assertions.append({
            "assertion_id": assertion_id, "clauses": list(clauses),
            "status": "FAIL" if reason else "PASS", "reason": reason,
            "command": args, "cwd": str(cwd), "exit_code": code,
            "expected_exit": expected_exit, "timeout_seconds": self.timeout,
            "input": input_record,
            "stdout": file_record(case / "stdout.json", self.directory),
            "stderr": file_record(case / "stderr.txt", self.directory),
        })


def _load_checker(path):
    spec = importlib.util.spec_from_file_location("e1_check_" + uuid.uuid4().hex, path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    return checker


def validate_report(report_path, *, module, candidate_root, trusted_root,
                    candidate_sha, verifier_sha, expected_run_id, expected_report_sha256):
    """Validate report bytes against the producer's independently retained digest.

    ``expected_report_sha256`` comes from the trusted process/receipt that created
    the report, never from the report being checked or a digest recomputed from it.
    """
    try:
        report_path = Path(report_path)
        require(report_path.is_file() and not report_path.is_symlink(), "Missing verification report")
        raw = report_path.read_bytes()
        require(isinstance(expected_report_sha256, str)
                and re.fullmatch(r"[0-9a-f]{64}", expected_report_sha256)
                and hashlib.sha256(raw).hexdigest() == expected_report_sha256,
                "Verification report digest does not match its independent anchor")
        report = json.loads(raw)
        required, checker, _ = configuration(module, trusted_root)
        require(report["schema"] == SCHEMA and report["module_id"] == module["module_id"]
                and report["candidate_sha"] == candidate_sha and report["verifier_sha"] == verifier_sha
                and report["run_id"] == expected_run_id, "Stale or unbound verification report")
        require(report["contracts"] == contract_bindings(module, trusted_root), "Report contract binding mismatch")
        require(report["verifier_files"] == verifier_files(checker, trusted_root), "Report checker binding mismatch")
        require(report["source_inventory"] == source_inventory(candidate_root, module["source_paths"]),
                "Report source inventory mismatch")
        rows = report["assertions"]
        ids = [row["assertion_id"] for row in rows]
        require(ids and len(ids) == len(set(ids)) and set(ids) == set(required),
                "Mandatory assertion IDs were missing, duplicated or not registered")
        allowed_clauses = {c for ref in report["contracts"] for c in ref["clauses"]}
        require({c for row in rows for c in row["clauses"]} == allowed_clauses,
                "A registered contract clause has no assertion")
        for row in rows:
            require(row["status"] == "PASS" and row["reason"] is None
                    and row["exit_code"] == row["expected_exit"], "Mandatory assertion did not pass")
            require(row["clauses"] and set(row["clauses"]) <= allowed_clauses
                    and row["command"], "Unbound assertion evidence")
            for field in ("input", "stdout", "stderr"):
                record = row[field]
                path = safe_path(report_path.parent, record["path"])
                require(file_record(path, report_path.parent) == record, "Assertion evidence changed or is missing")
        for record in report["supporting_inputs"]:
            path = safe_path(report_path.parent, record["path"])
            require(file_record(path, report_path.parent) == record, "Supporting input changed or is missing")
        require(report["status"] == "PASS" and not report["errors"], "Independent verification failed")
        return report
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError("Missing or invalid verification report/evidence") from exc


def verify_module(module, candidate_root, trusted_root, output, candidate_sha,
                  verifier_sha, timeout_seconds=None):
    """Return {path, sha256} from trusted memory, or fail with retained evidence."""
    require(all(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha)
                for sha in (candidate_sha, verifier_sha)), "Exact candidate and verifier SHAs required")
    trusted_root = Path(trusted_root).resolve()
    candidate_root = Path(candidate_root).resolve()
    required, checker, timeout = configuration(module, trusted_root)
    if timeout_seconds is not None:
        require(type(timeout_seconds) in (int, float) and math.isfinite(timeout_seconds)
                and timeout_seconds > 0, "Invalid timeout override")
        timeout = min(timeout, timeout_seconds)
    contracts = contract_bindings(module, trusted_root)
    sources = source_inventory(candidate_root, module["source_paths"])
    verifier = verifier_files(checker, trusted_root)
    run_id = uuid.uuid4().hex
    directory = Path(output).resolve() / "verification" / module["module_id"] / run_id
    directory.mkdir(parents=True, exist_ok=False)
    context = Context(candidate_root, trusted_root, directory, contracts, timeout)
    errors = []
    try:
        _load_checker(checker).verify(context)
    except Exception as exc:
        errors.append("Trusted checker stopped: " + type(exc).__name__)
    ids = [row["assertion_id"] for row in context.assertions]
    passed = (not errors and bool(ids) and len(ids) == len(set(ids))
              and set(ids) == set(required) and all(row["status"] == "PASS" for row in context.assertions))
    report = {"schema": SCHEMA, "module_id": module["module_id"], "run_id": run_id,
              "candidate_sha": candidate_sha, "verifier_sha": verifier_sha,
              "status": "PASS" if passed else "FAIL", "contracts": contracts,
              "source_inventory": sources, "verifier_files": verifier,
              "assertions": context.assertions, "supporting_inputs": context.inputs, "errors": errors}
    report_path = directory / "report.json"
    raw = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf8")
    report_sha256 = hashlib.sha256(raw).hexdigest()
    report_path.write_bytes(raw)
    try:
        validate_report(report_path, module=module, candidate_root=candidate_root,
                        trusted_root=trusted_root, candidate_sha=candidate_sha,
                        verifier_sha=verifier_sha, expected_run_id=run_id,
                        expected_report_sha256=report_sha256)
    except ValueError as exc:
        report["status"] = "FAIL"
        report["errors"].append(str(exc))
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        raise ValueError(f"{module['module_id']} independent verification failed; report: {report_path}") from exc
    return {"path": report_path, "sha256": report_sha256}
