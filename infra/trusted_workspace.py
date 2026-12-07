"""Assemble approved verification code with exact candidate runtime snapshots.

The registry and tests come from verifier_sha. Only its registered source_paths
come from candidate_sha; deleted candidate files never fall back to verifier code.
No candidate code is executed while preparing this workspace.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


REGISTRY = "infra/modules.json"
BINDING = "infra/trusted_binding.json"
STATE = "03_STATE.json"
PROJECTION = "infra/state_projection.json"
CONTROL_ROOTS = ("infra", ".github")
FROZEN_INPUT_ROOTS = ("deliveries/C2/C2_CODEX_ENGINEER_001/examples",
                      "deliveries/C2/C2_CODEX_ENGINEER_001/evidence")
GOVERNANCE_FILES = {"MANIFEST.json", ".gitignore", ".gitattributes", "receipt.json", "DELIVERY_RECEIPT.json",
                    "acceptance.json", "commander_acceptance.json", "delivery_manifest.json",
                    "archive_reference.json", "SOURCE_RECORD.json"}
EXECUTABLE_SUFFIXES = {".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".so", ".dll", ".exe"}
DEPENDENCY_FILES = {"pyproject.toml", "uv.lock", "poetry.lock", "Pipfile", "Pipfile.lock",
                    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"}
MODULE_FIELDS = {"module_id", "status", "entrypoint", "source_paths", "depends_on",
                 "contract_refs", "verification", "metadata"}
TRUST_FIELDS = MODULE_FIELDS - {"status", "metadata"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def relative_path(value):
    require(isinstance(value, str) and value and "\\" not in value and ":" not in value
            and not any(ord(c) < 32 for c in value), "Invalid repository path")
    path = PurePosixPath(value)
    require(path.parts and not path.is_absolute() and path.as_posix() == value
            and not {".", "..", ".git"}.intersection(path.parts), "Unsafe repository path")
    return value


def within(path, root):
    return path == root or path.startswith(root + "/")


def git(repository, *args):
    return subprocess.check_output(["git", "-C", str(repository), *args], stderr=subprocess.PIPE)


def snapshot(repository, sha):
    require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha), "An exact commit SHA is required")
    require(git(repository, "rev-parse", sha + "^{commit}").decode().strip() == sha,
            "Commit object does not match the requested SHA")
    rows = {}
    for row in git(repository, "ls-tree", "-rz", "--full-tree", sha).split(b"\0"):
        if not row:
            continue
        meta, raw_path = row.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        path = relative_path(raw_path.decode("utf8"))
        require(mode in ("100644", "100755") and kind == "blob",
                f"Symlinks, submodules and non-regular entries are not allowed: {path}")
        rows[path] = (mode, oid)
    require(BINDING not in rows, "Runtime trust binding must not be supplied by a commit")
    return rows


def blob(repository, tree, path):
    require(path in tree, f"Missing snapshot file: {path}")
    raw = git(repository, "cat-file", "blob", tree[path][1])
    require(len(raw) <= 2_000_000, f"Snapshot file exceeds the engineering size bound: {path}")
    return raw


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "Duplicate registry JSON key")
        value[key] = item
    return value


def load_registry(raw):
    rows = json.loads(raw, object_pairs_hook=unique_object)
    require(isinstance(rows, list) and rows, "Module registry must be a nonempty list")
    modules = {}
    paths = []
    for row in rows:
        require(isinstance(row, dict) and not set(row) - MODULE_FIELDS,
                "Unknown module registry fields; extensions belong in metadata")
        require(TRUST_FIELDS <= row.keys(), "Trusted module registration is incomplete")
        if "metadata" in row:
            require(isinstance(row["metadata"], dict)
                    and len(json.dumps(row["metadata"], allow_nan=False).encode("utf8")) <= 16384,
                    "Module metadata must be a bounded object")
        name = row["module_id"]
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]+", name)
                and name not in modules, "Invalid or duplicate module ID")
        require(row.get("status") in ("QUEUED", "IMPLEMENTED"), "Unknown module implementation status")
        require(isinstance(row["source_paths"], list) and row["source_paths"], "Missing registered runtime paths")
        relative_path(row["entrypoint"])
        for path in row["source_paths"]:
            relative_path(path)
            require(not any(within(path, root) or within(root, path) for root in CONTROL_ROOTS)
                    and path not in (STATE, PROJECTION, REGISTRY, "02_SEMANTIC_CONTRACT.md", "MANIFEST.json"),
                    "Runtime paths overlap trusted controls")
            require(not any(within(path, p) or within(p, path) for p in paths), "Overlapping runtime paths")
            paths.append(path)
        require(any(within(row["entrypoint"], p) for p in row["source_paths"]),
                "Module entrypoint is not inside registered runtime paths")
        deps = row["depends_on"]
        require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                and len(set(deps)) == len(deps) and name not in deps, "Invalid module dependencies")
        require(isinstance(row["contract_refs"], list), "Invalid contract references")
        for ref in row["contract_refs"]:
            require(isinstance(ref, dict) and set(ref) == {"path", "sha256", "clauses"}, "Invalid contract binding")
            relative_path(ref["path"])
            require(isinstance(ref["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", ref["sha256"])
                    and isinstance(ref["clauses"], list) and ref["clauses"]
                    and all(isinstance(c, str) and c for c in ref["clauses"]), "Incomplete contract binding")
        verification = row["verification"]
        if verification is not None:
            require(isinstance(verification, dict)
                    and set(verification) == {"entrypoint", "required_assertions", "timeout_seconds"},
                    "Invalid verification registration")
            relative_path(verification["entrypoint"])
            assertions = verification["required_assertions"]
            require(isinstance(assertions, list) and assertions
                    and all(isinstance(a, str) and a for a in assertions)
                    and len(set(assertions)) == len(assertions), "Missing or duplicate required assertions")
            require(type(verification["timeout_seconds"]) is int and 0 < verification["timeout_seconds"] <= 1200,
                    "Invalid verification timeout")
        modules[name] = row
    for row in modules.values():
        require(set(row["depends_on"]) <= modules.keys(), "Module dependency is not registered")
        controls = [ref["path"] for ref in row["contract_refs"]]
        if row["verification"]:
            controls.append(row["verification"]["entrypoint"])
        require(not any(within(control, path) for control in controls for path in paths),
                "Contract or independent verifier overlaps candidate runtime")
    unresolved = {name: set(row["depends_on"]) for name, row in modules.items()}
    while unresolved:
        ready = {name for name, deps in unresolved.items() if not deps}
        require(ready, "Cyclic module dependencies")
        unresolved = {name: deps - ready for name, deps in unresolved.items() if name not in ready}
    return modules


def executable(path, entry):
    name = PurePosixPath(path).name
    return (entry[0] == "100755" or PurePosixPath(path).suffix in EXECUTABLE_SUFFIXES
            or name in DEPENDENCY_FILES or name.startswith("requirements") and name.endswith(".txt"))


def control_file(path):
    """Only explicit governance/test files may retain trusted bytes when changed.

    Other data files may be runtime resources, regardless of their extension.
    They must be registered before they can be supplied to candidate execution.
    """
    item = PurePosixPath(path)
    return (any(within(path, root) for root in (*CONTROL_ROOTS, *FROZEN_INPUT_ROOTS))
            or "tests" in item.parts or item.suffix == ".md" or item.name in GOVERNANCE_FILES)


def select_sources(repository, trusted_tree, candidate_tree):
    """Return the trusted registry and all modules that must actually be verified."""
    trusted = load_registry(blob(repository, trusted_tree, REGISTRY))
    candidate = load_registry(blob(repository, candidate_tree, REGISTRY))
    require(trusted.keys() <= candidate.keys(), "Candidate cannot remove trusted module registrations")
    all_paths = [p for row in trusted.values() for p in row["source_paths"]]
    proposed = [f"{name}.{key}" for name in candidate for key in sorted(TRUST_FIELDS)
                if name not in trusted or trusted[name][key] != candidate[name][key]]
    if proposed:
        # A control-only PR can establish the next independently reviewed baseline
        # without using that proposal to judge itself. Existing runtime must remain
        # byte-identical, and newly covered paths cannot smuggle in implementation.
        require(all(trusted_tree.get(p) == candidate_tree.get(p)
                    for p in trusted_tree.keys() | candidate_tree.keys()
                    if any(within(p, root) for root in all_paths)),
                "Runtime changes and trust-scope proposals must be reviewed separately")
        proposed_paths = [p for row in candidate.values() for p in row["source_paths"]]
        require(not any(any(within(p, root) for root in proposed_paths)
                        and not any(within(p, root) for root in all_paths) for p in candidate_tree),
                "New trust scope already contains candidate runtime; approve registration before implementation")
        for name, row in candidate.items():
            if name not in trusted:
                require(row["status"] == "QUEUED", "A new registration must remain QUEUED until implemented")
            if row["verification"]:
                require(row["verification"]["entrypoint"] in candidate_tree,
                        "Proposed independent verification entrypoint is missing")
            for ref in row["contract_refs"]:
                require(sha256_file(repository, candidate_tree, ref["path"]) == ref["sha256"],
                        "Proposed contract reference does not bind candidate bytes")
    require(not any(within(path, root) for path in trusted_tree.keys() | candidate_tree.keys()
                    if "tests" in PurePosixPath(path).parts for root in all_paths),
            "Runtime paths overlap frozen tests")
    required = []
    for name, row in trusted.items():
        present = lambda tree: any(any(within(p, root) for root in row["source_paths"]) for p in tree)
        needed = row["status"] == "IMPLEMENTED" or candidate[name]["status"] == "IMPLEMENTED" or present(trusted_tree) or present(candidate_tree)
        if not needed:
            continue
        required.append(name)
        require(row["verification"] and row["contract_refs"], f"Module {name} has runtime code but no approved verification contract")
        for path in row["source_paths"]:
            require(any(within(p, path) for p in candidate_tree), f"Module {name} is missing a required runtime path: {path}")
        require(row["entrypoint"] in candidate_tree, f"Module {name} is missing its runtime entrypoint")
        require(row["verification"]["entrypoint"] in trusted_tree, f"Module {name} has no trusted verification entrypoint")
        for ref in row["contract_refs"]:
            raw = blob(repository, trusted_tree, ref["path"])
            require(hashlib.sha256(raw).hexdigest() == ref["sha256"], f"Frozen contract digest mismatch for {name}")
            require(proposed or candidate_tree.get(ref["path"]) == trusted_tree[ref["path"]],
                    f"Candidate changes frozen contract for {name}; approve the verifier baseline first")
    for name in required:
        require(set(trusted[name]["depends_on"]) <= set(required), f"Module {name} has an unavailable runtime dependency")
    # Candidate governance/test proposals never replace the trusted harness. New
    # runtime entrypoints and dependency files need a source_paths registration.
    ignored = []
    verification_paths = {row["verification"]["entrypoint"] for row in (*trusted.values(), *candidate.values())
                          if row["verification"]}
    contract_paths = {ref["path"] for row in (*trusted.values(), *candidate.values()) for ref in row["contract_refs"]}
    for path in sorted(trusted_tree.keys() | candidate_tree.keys()):
        if trusted_tree.get(path) == candidate_tree.get(path) or any(within(path, root) for root in all_paths):
            continue
        if path in (STATE, PROJECTION):
            continue
        control = control_file(path) or path in verification_paths or path in contract_paths
        entry = candidate_tree.get(path) or trusted_tree[path]
        require(control or not executable(path, entry), f"Unregistered candidate execution or dependency path: {path}")
        require(control, f"Unregistered candidate runtime resource path: {path}")
        ignored.append(path)
    return trusted, candidate, required, ignored, proposed


def sha256_file(repository, tree, path):
    return hashlib.sha256(blob(repository, tree, path)).hexdigest()


def assemble(repository, candidate_sha, verifier_sha, output, *, verifier_source="LOCAL_REVIEW",
             authorization_raw=None, authorization_sha256=None,
             delegation_grant_raw=None, delegation_grant_sha256=None, delegation_review_raw=None, now=None):
    repository, output = Path(repository).resolve(), Path(output).absolute()
    require(not output.exists() and not output.is_symlink(), "Trusted workspace must be a new directory")
    require(not any(p.is_symlink() for p in output.parents), "Trusted workspace has a symlink ancestor")
    require(verifier_source in ("LOCAL_REVIEW", "PROTECTED_MAIN"), "Unknown verifier provenance")
    if verifier_source == "PROTECTED_MAIN":
        require(os.environ.get("GITHUB_REF") == "refs/heads/main"
                and os.environ.get("GITHUB_SHA") == verifier_sha, "Verifier is not this protected-main workflow commit")
    trusted_tree = snapshot(repository, verifier_sha)
    candidate_tree = snapshot(repository, candidate_sha)
    modules, candidate, required, ignored, proposed = select_sources(repository, trusted_tree, candidate_tree)
    # This import is from the trusted script directory, never from candidate code.
    if __package__:
        from .state_validation import W4_ROUTE_B, validate_projection, w4_route_binding
    else:
        from state_validation import W4_ROUTE_B, validate_projection, w4_route_binding
    candidate_state = blob(repository, candidate_tree, STATE)
    candidate_projection = blob(repository, candidate_tree, PROJECTION)
    base_state = blob(repository, trusted_tree, STATE)
    now = now or datetime.now(timezone.utc)
    delegation = None
    if delegation_review_raw is not None:
        if __package__:
            from .state_delegation import CONFIG, CRITERIA, REPOSITORY, authorize, criteria_digest
        else:
            from state_delegation import CONFIG, CRITERIA, REPOSITORY, authorize, criteria_digest
        if verifier_source == "PROTECTED_MAIN":
            require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong protected repository for delegation")
        headers = git(repository, "cat-file", "commit", candidate_sha).split(b"\n\n", 1)[0].splitlines()
        require([line for line in headers if line.startswith(b"parent ")] == [b"parent " + verifier_sha.encode("ascii")],
                "A delegated candidate must be a single commit directly on the protected verifier")
        changed = {p for p in trusted_tree.keys() | candidate_tree.keys() if trusted_tree.get(p) != candidate_tree.get(p)}
        require({STATE, PROJECTION} <= changed <= {STATE, PROJECTION, "MANIFEST.json"},
                "A delegated PR may change only state, projection and their manifest")
        authorization_raw, delegation = authorize(
            config_raw=blob(repository, trusted_tree, CONFIG), grant_raw=delegation_grant_raw,
            registered_digest=delegation_grant_sha256, review_raw=delegation_review_raw,
            now=now, base_sha=verifier_sha, candidate_sha=candidate_sha, base_raw=base_state,
            state_raw=candidate_state, projection_raw=candidate_projection,
            frozen_criteria_sha256=criteria_digest({p: blob(repository, trusted_tree, p) for p in CRITERIA}))
        authorization_sha256 = hashlib.sha256(authorization_raw).hexdigest()
    state_result = validate_projection(
        candidate_state, candidate_projection, trusted_state_raw=base_state,
        trusted_projection_raw=blob(repository, trusted_tree, PROJECTION) if PROJECTION in trusted_tree else None,
        authorization_raw=authorization_raw, authorization_sha256=authorization_sha256, candidate_sha=candidate_sha,
        verified_delegation=delegation is not None, now=now)
    if delegation is not None:
        state_result["delegation"] = delegation
    tasks = {task["task_id"]: task for task in json.loads(candidate_state)["tasks"]}
    if w4_route_binding(tasks) is not None:
        for key in ("contract", "d1"):
            path, expected = W4_ROUTE_B[key + "_ref"], W4_ROUTE_B[key + "_sha256"]
            require(sha256_file(repository, trusted_tree, path) == sha256_file(repository, candidate_tree, path) == expected,
                    "W4 route B evidence differs from the trusted version")
    runtime_paths = [p for row in modules.values() for p in row["source_paths"]]
    selected = {p: (trusted_tree, "VERIFIER") for p in trusted_tree
                if not any(within(p, root) for root in runtime_paths)}
    selected.update({p: (candidate_tree, "CANDIDATE") for p in candidate_tree
                     if any(within(p, root) for root in runtime_paths) or p in (STATE, PROJECTION)})
    require(not any(parent.as_posix() in selected for path in selected
                    for parent in PurePosixPath(path).parents), "Runtime snapshot conflicts with a trusted file path")
    binding = {"schema": "E1_TRUSTED_BINDING_V1", "candidate_sha": candidate_sha,
               "verifier_sha": verifier_sha, "verifier_source": verifier_source,
               "required_modules": required, "state_verification": state_result,
               "candidate_registry_sha256": hashlib.sha256(blob(repository, candidate_tree, REGISTRY)).hexdigest(),
               "verifier_registry_sha256": hashlib.sha256(blob(repository, trusted_tree, REGISTRY)).hexdigest(),
               "ignored_control_changes": ignored, "proposed_control_changes": proposed, "modules": []}
    # Validate every byte before writing; the destination never contains a partial
    # old-source overlay and cannot contain a candidate-supplied trust receipt.
    contents = {p: blob(repository, tree, p) for p, (tree, _) in selected.items()}
    for name, row in modules.items():
        sources = [{"path": p, "sha256": hashlib.sha256(contents[p]).hexdigest(), "bytes": len(contents[p])}
                   for p in sorted(contents) if any(within(p, root) for root in row["source_paths"])]
        verification = row["verification"]
        verifier_hash = (hashlib.sha256(contents[verification["entrypoint"]]).hexdigest()
                         if verification and verification["entrypoint"] in contents else None)
        binding["modules"].append({"module_id": name, "required": name in required,
                                   "candidate_status": candidate[name]["status"], "source_paths": row["source_paths"],
                                   "source_inventory": sources, "contract_refs": row["contract_refs"],
                                   "verification": verification, "verifier_sha256": verifier_hash})
    output.mkdir(parents=True)
    for path, raw in contents.items():
        dest = output / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        dest.chmod(0o755 if selected[path][0][path][0] == "100755" else 0o644)
    (output / BINDING).write_text(json.dumps(binding, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return binding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--verifier-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verifier-source", choices=("LOCAL_REVIEW", "PROTECTED_MAIN"), default="LOCAL_REVIEW")
    args = parser.parse_args()
    try:
        authorization = os.environ.get("E1_STATE_AUTHORIZATION")
        grant = os.environ.get("E1_STATE_DELEGATION_GRANT")
        review = os.environ.get("E1_STATE_DELEGATION_REVIEW")
        binding = assemble(args.repository, args.candidate_sha, args.verifier_sha, args.output,
                           verifier_source=args.verifier_source,
                           authorization_raw=authorization.encode("utf8") if authorization else None,
                           authorization_sha256=os.environ.get("E1_STATE_AUTHORIZATION_SHA256"),
                           delegation_grant_raw=grant.encode("utf8") if grant else None,
                           delegation_grant_sha256=os.environ.get("E1_STATE_DELEGATION_GRANT_SHA256"),
                           delegation_review_raw=review.encode("utf8") if review else None)
        print(f"Trusted runtime snapshot prepared: {len(binding['required_modules'])} required modules; "
              f"candidate {binding['candidate_sha']}; verifier {binding['verifier_sha']} ({binding['verifier_source']})")
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Trusted workspace rejected: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
