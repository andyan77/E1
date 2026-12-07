"""Run E1 integrity, semantic, frozen regression and integration gates."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen
from state_validation import validate_projection_binding, validate_state
from verification import verify_module, source_inventory


ROOT = Path(__file__).resolve().parents[1]
C2 = ROOT / "deliveries/C2/C2_CODEX_ENGINEER_001"
ASSETS = ROOT / "infra/assets.json"
MODULES = ROOT / "infra/modules.json"
ALLOWED_SUFFIXES = {".md",".json",".py",".diff",".sh",".txt",".log",".yml",".yaml",".gitignore",".gitattributes"}
SAFE_GIT_ROOTS = {"infra","tools","templates","baseline","deliveries",".github","modules"}
REFERENCE_MARKER = re.compile(rb'"(?:sealed_rounds|anonymous_mapping|reference_judgments|raw_answers|sealed_round_attempts)"\s*:\s*[\[{]|(?:C|M|S|O)-[A-F0-9]{16}')


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest() if hasattr(hashlib,"file_digest") else digest_py310(stream)


def digest_py310(stream):
    import hashlib
    current=hashlib.sha256()
    for chunk in iter(lambda:stream.read(1024*1024),b""):
        current.update(chunk)
    return current.hexdigest()


def track():
    output=subprocess.check_output(["git","ls-files","-z"],cwd=ROOT)
    return sorted(Path(n.decode("utf8")) for n in output.split(b"\0") if n and n!=b"MANIFEST.json")


def make_manifest():
    state=read(ROOT/"03_STATE.json")
    rows=[{"path":p.as_posix(),"sha256":digest(ROOT/p),"bytes":(ROOT/p).stat().st_size} for p in track()]
    out={"schema":"E1_ENGINEERING_MANIFEST_V1",
         **{k:state[k] for k in ("release_id","state_revision","semantic_version")},"files":rows}
    (ROOT/"MANIFEST.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def integrity_tree():
    state=read(ROOT/"03_STATE.json")
    manifest=read(ROOT/"MANIFEST.json")
    require(manifest["schema"]=="E1_ENGINEERING_MANIFEST_V1","Manifest schema")
    require(all(manifest[k]==state[k] for k in ("release_id","state_revision","semantic_version")),"Manifest release/version binding")
    indexed={row["path"]:row for row in manifest["files"]}
    tracked=track()
    require(len(indexed)==len(manifest["files"]) and set(indexed)=={p.as_posix() for p in tracked},"Manifest exact Git inventory")
    for i,p in enumerate(tracked,1):
        full=ROOT/p
        require((len(p.parts)==1 or p.parts[0] in SAFE_GIT_ROOTS)
                and (p.suffix in ALLOWED_SUFFIXES or p.name in ALLOWED_SUFFIXES)
                and not any(q.is_symlink() for q in (full,*full.parents) if q==ROOT or ROOT in q.parents)
                and full.is_file() and full.stat().st_size<=2_000_000,"Rejected file type, scope, size or link")
        require(full.stat().st_size==indexed[p.as_posix()]["bytes"] and digest(full)==indexed[p.as_posix()]["sha256"],
                f"Manifest SHA-256 or size mismatch at tracked entry {i}")
        raw=full.read_bytes()
        markers={match.group() for match in REFERENCE_MARKER.finditer(raw)}
        if p.as_posix()=="tools/w3/d021/audit.py":
            # These two literal IDs are the original synthetic isolation negative controls.
            markers-={b"M-"+b"CAFEBABECAFEBABE",b"C-"+b"0123456789ABCDEF"}
        require(not markers,"Blind or private structured data rejected")
    forbid=ROOT/"deliveries/W3"
    require(not forbid.exists(),"Restricted W3 delivery tree")
    # Public consistency does not grant authority. The separately trusted
    # workspace gate checks base -> candidate authorization before execution.
    validate_projection_binding((ROOT/"03_STATE.json").read_bytes(), (ROOT/"infra/state_projection.json").read_bytes())
    print(f"G1 tree verified: {len(tracked)} tracked files, revision {state['state_revision']}")


def seed_assets(directory):
    directory.mkdir(parents=True,exist_ok=True)
    for filename, row in read(ASSETS)["files"].items():
        dest=directory/filename
        url=os.environ.get(row["seed_env"],"")
        origin=urlsplit(url)
        require(origin.scheme=="https" and origin.hostname and origin.hostname.endswith(".oaiusercontent.com"),
                "Provide temporary Drive materialization URL for seed")
        incoming=dest.with_suffix(".download")
        try:
            with urlopen(url,timeout=90) as stream, incoming.open("xb") as output:
                total=0
                for chunk in iter(lambda:stream.read(1024*1024),b""):
                    total+=len(chunk)
                    require(total<=row["bytes"],"Unexpected inbound asset size")
                    output.write(chunk)
            verify_asset(incoming,row)
            incoming.replace(dest)
        except Exception:
            if incoming.is_file():
                incoming.unlink()
            raise ValueError("Private Drive asset seed failed integrity, connection or expiry check") from None
    print("Verified two Drive archival input objects for private CI cache")


def verify_asset(path,row):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size==row["bytes"]
            and digest(path)==row["sha256"],"Required external asset missing or failed SHA-256")


def execute(tool, arguments, log, cwd=ROOT):
    log.parent.mkdir(parents=True,exist_ok=True)
    command=[sys.executable,"-X","utf8","-B",str(tool),*map(str,arguments)]
    with log.open("wb") as stream:
        result=subprocess.run(command,cwd=cwd,stdout=stream,stderr=subprocess.STDOUT,check=False)
    log.with_suffix(".exit").write_text(f"{result.returncode}\n",encoding="ascii")
    require(result.returncode==0,f"Original tool exited {result.returncode}; diagnostic held outside CI output")


def restore_inputs(directory,prepared,output):
    for n,row in read(ASSETS)["files"].items():
        verify_asset(directory/n,row)
    execute(C2/"tests/prepare_inputs.py",["--master-zip",directory/"revision11.zip","--w2-r001-zip",directory/"w2-r001.zip",
                                        "--output",prepared],output/"prepare.log")
    execute(prepared/"master/tools/verify_handoff.py",["--root",prepared/"master",
             "--output",output/"revision11_handoff.json"],output/"revision11_handoff.log")
    restored=read(output/"revision11_handoff.json")
    require(restored["state_revision"]==11 and restored["status"]=="PASS","Frozen replay master")
    print(f"G1 original archives verified; Revision 11 handoff entries {restored['files_checked']}")


def recorded_json(path):
    match = re.search(r"^```json\n(.*?)^```$", path.read_text(encoding="utf8"), re.MULTILINE | re.DOTALL)
    require(match is not None, f"Missing JSON record in {path.name}")
    return json.loads(match.group(1))


def observe_development_call(evidence):
    """Recover read results and answer directly from the private native trace."""
    trace = evidence / "result/trace.jsonl"
    inputs = evidence / "input"
    requested, reads, initialized, results = {}, [], [], []
    with trace.open(encoding="utf8") as stream:
        for line in stream:
            event = json.loads(line)
            if event["type"] == "system" and event.get("subtype") == "init":
                initialized.append(event)
            if event["type"] == "result":
                results.append(event)
            message = event.get("message")
            if not isinstance(message, dict):
                continue
            for block in message.get("content", []):
                if not isinstance(block, dict):
                    continue
                if block["type"] == "tool_use":
                    args = block["input"]
                    require(len(initialized) == 1 and block["name"] == "Read" and set(args) == {"file_path"},
                            "Development evidence contains a non-full-file Read")
                    path = Path(args["file_path"])
                    require(path.is_absolute() and path.parent == Path(initialized[0]["cwd"])
                            and block["id"] not in requested, "Read location or identity does not match the run")
                    requested[block["id"]] = path.name
                if block["type"] == "tool_result":
                    name = requested.pop(block["tool_use_id"], None)
                    require(name is not None and block.get("is_error") is not True
                            and event["session_id"] == initialized[0]["session_id"],
                            "Unbound, failed or cross-session Read result")
                    source = inputs / name
                    raw = source.read_bytes()
                    content = block["content"]
                    metadata = event.get("tool_use_result", {})
                    is_image = metadata.get("type") == "image"
                    if is_image:
                        require(metadata["file"]["originalSize"] == len(raw),
                                f"Image source size differs from the native read: {name}")
                        require(isinstance(content, list) and len(content) == 1 and
                                content[0]["type"] == "image", f"Missing image response: {name}")
                        payload = base64.b64decode(content[0]["source"]["data"], validate=True)
                        require(bool(payload), f"Empty image response: {name}")
                    else:
                        text = "\n".join(f"{i}\t{line}" for i, line in enumerate(raw.decode("utf8").split("\n"), 1))
                        require(text == content, f"Read text does not equal source bytes: {name}")
                        payload = content.encode("utf8")
                    reads.append({"file": name, "sha256": hashlib.sha256(raw).hexdigest(),
                                  "image_response": is_image, "payload_sha256": hashlib.sha256(payload).hexdigest()})
    require(len(initialized) == len(results) == 1 and not requested, "Incomplete native trace")
    launch, result = initialized[0], results[0]
    require(result["subtype"] == "success" and not result["is_error"]
            and result["session_id"] == launch["session_id"]
            and launch["model"] in result["modelUsage"], "Native model, session or result mismatch")
    answer = (result["result"].strip() + "\n").encode("utf8")
    require((evidence / "result/answer.md").read_bytes() == answer, "Actual answer does not match the native trace")
    return {"session_id": launch["session_id"], "model": launch["model"], "trace_sha256": digest(trace),
            "answer_sha256": hashlib.sha256(answer).hexdigest(), "reads": reads}


def entry_path(root, text, label):
    links = re.findall(rf"^- {re.escape(label)}：\[[^\]]+\]\(([^)]+)\)$", text, re.MULTILINE)
    require(len(links) == 1, f"Expected one project entry for {label}")
    path = Path(links[0])
    require(not path.is_absolute() and ".." not in path.parts and
            (root / path).resolve().is_relative_to(root.resolve()) and (root / path).is_file(),
            f"Invalid project entry for {label}")
    return path


def verify_candidate_run(root, receipt_path, evidence):
    candidate = receipt_path.parent
    receipt = read(root / receipt_path)
    run = recorded_json(root / candidate / "RUN-READBACK.md")
    proof = recorded_json(root / candidate / "OBSERVED-RUN.md")
    inputs = recorded_json(root / candidate / "RUN-INPUTS.md")
    planned_sources = [inputs["core"], inputs["task"], *inputs["resources"]]
    planned = [(name, False) for name in planned_sources]
    planned.extend((row["file"], row["image_response"]) for row in inputs["works"])
    require(all(Path(name).name == name and name not in {"", ".", ".."} and type(image) is bool
                for name, image in planned) and len(set(name for name, _ in planned)) == len(planned)
            and inputs["works"], "Invalid frozen run input inventory")
    observed = {row["file"]: row for row in proof["reads"]}
    require({name: row["image_response"] for name, row in observed.items()} == dict(planned)
            and len(proof["reads"]) == len(planned), "Required actual work or input read is missing")
    require([{k: v for k, v in row.items() if k != "payload_sha256"} for row in proof["reads"]] == run["reads"]
            and receipt["materials_read"] == run["reads"], "Material receipts disagree with observed reads")
    conditions = receipt["runtime_conditions"]
    require(receipt["runtime_model"] == proof["model"] and proof["model"] in run["model"]
            and receipt["session_label"] == run["session_id"] == proof["session_id"]
            and conditions["trace_sha256"] == run["trace_sha256"] == proof["trace_sha256"]
            and conditions["answer_sha256"] == run["answer_sha256"] == proof["answer_sha256"]
            and receipt["condition_refs"] and receipt["acceptance_scope"],
            "Candidate submission does not bind actual model, session, answer and runtime scope")
    identity = receipt["candidate_identity"]
    require(identity["id"] == receipt["candidate"], "Candidate identifier mismatch")
    resources = identity.get("resources_sha256")
    if resources is None:
        resources = {}
        if "editorial_resource_sha256" in identity:
            resources["EDITORIAL-RESOURCE.md"] = identity["editorial_resource_sha256"]
    require(set(resources) == set(inputs["resources"]), "Candidate resources do not match frozen run inputs")
    sources = {inputs["core"]: identity["core_sha256"], **resources}
    for name, expected in sources.items():
        require(expected == observed[name]["sha256"] == digest(root / candidate / name),
                f"Actual run source mismatch: {name}")
    if evidence is not None:
        for name, row in observed.items():
            require(digest(evidence / "input" / name) == row["sha256"],
                    f"Preserved input bytes differ from observed-run digest: {name}")
        require(observe_development_call(evidence) == proof, "Private native evidence differs from published witness")
    return receipt["candidate"]


def project_context(root=ROOT, evidence=None):
    """Resolve the current handoff against the state and canonical scope."""
    contract = "02_SEMANTIC_CONTRACT.md"
    scope_fragment = "6-专业判断函数模型jf-10"
    scope_ref = f"{contract}#{scope_fragment}"
    entry = "00_START_HERE.md"
    entry_text = (root / entry).read_text(encoding="utf8")
    receipt_path = entry_path(root, entry_text, "当前已实跑开发候选")
    review = entry_path(root, entry_text, "E1 审查试用")
    call = receipt_path.parent / "CALL.md"
    state = read(root / "03_STATE.json")
    text = (root / contract).read_text(encoding="utf8")
    clauses = re.findall(r"^\| (F[0-9]{2}) ", text, re.MULTILINE)
    require(clauses == [f"F{i:02d}" for i in range(1, 9)], "Project scope clauses are missing, out of order or duplicated")
    require("## 6 专业判断函数模型（JF-1.0）" in text, "Project scope section is missing")
    consumers = (
        entry, "01_IMPLEMENTATION_PLAN.md", "AGENTS.md", "infra/OPERATIONS.md",
        "infra/CONTRACT_COVERAGE.md", call, review,
    )
    for name in consumers:
        path = root / name
        links = re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8"))
        require(any(link.endswith(f"#{scope_fragment}") and
                    (path.parent / link.split("#")[0]).resolve() == (root / contract).resolve()
                    for link in links), f"Canonical scope reference missing from {name}")
    for label, key in (("状态修订", "state_revision"), ("语义版本", "semantic_version"), ("发布版本", "release_id")):
        require(f"{label}：{state[key]}" in entry_text.splitlines(), f"Current entry {label} differs from state")
    tasks = {row["task_id"]: row for row in state["tasks"]}
    active = {task: tasks[task]["status"] for task in state["next_tasks"]}
    action = re.search(r"^## 当前执行动作\n(.*?)^## ", entry_text, re.MULTILINE | re.DOTALL)
    require(action is not None, "Current execution action is missing")
    pairs = re.findall(r"^- 当前行动绑定：([A-Z][A-Z0-9-]*) / ([A-Z_]+)$", action.group(1), re.MULTILINE)
    require(len(pairs) == len(active) and dict(pairs) == active, "Current action does not match active task and state")
    receipt = read(root / "templates/DELIVERY_RECEIPT.json")
    require(receipt["semantic_version"] == state["semantic_version"] and
            receipt["base_revision"] is None and {"candidate_identity", "condition_refs", "acceptance_scope"} <= receipt.keys(),
            "Delivery template does not support the current candidate evidence")
    modules = read(root / "infra/modules.json")
    require(all(m["metadata"]["professional_scope_ref"] == scope_ref for m in modules), "Module routing refers to another project scope")
    c2 = next(m for m in modules if m["module_id"] == "C2")
    require(any(x["path"] == contract and x["sha256"] == digest(root / contract) for x in c2["contract_refs"]),
            "C2 canonical contract digest mismatch")
    candidate = verify_candidate_run(root, receipt_path, evidence)
    return {"contract": contract, "scope": "JF-1.0", "contract_sha256": digest(root / contract),
            "state_revision": state["state_revision"], "active_tasks": active,
            "current_action": action.group(1).strip(),
            "acceptance_basis": scope_ref,
            "execution_plan": "01_IMPLEMENTATION_PLAN.md", "candidate": candidate,
            "call": call.as_posix(), "review": review.as_posix()}


def semantic(state=None):
    state=read(ROOT/"03_STATE.json") if state is None else state
    validate_state(state)
    project_context()
    evidence=read(ROOT/"infra/historical_evidence.json")
    require(evidence["historical_result"]=="FAIL" and evidence["engineering_submission_status"]=="SUBMITTED",
            "Historical failure or acceptance disposition changed")


def boundaries(prepared,output):
    semantic()
    execute(C2/"tests/check_boundaries.py",["--w2-root",prepared/"w2","--calibration",prepared/"baseline/校准材料",
            "--budget-base",C2/"evidence/budget_base.json","--output",output/"boundaries"],output/"c2-boundaries.log")
    summary=read(output/"boundaries/summary.json")
    fields=("budget_total","budget_passed","extra_controls_total","extra_controls_passed")
    values=[summary[k] for k in fields]
    require(summary["status"]=="PASS" and values==[11,11,10,10],"Original C2 error and compatibility controls")
    print("G2 frozen semantics and original interface controls verified: 11/11 budget, 10/10 engineering")


def regress(prepared,output):
    calibration=prepared/"baseline/校准材料"
    execute(C2/"tests/replay.py",["--master",prepared/"master","--w2-root",prepared/"w2","--calibration",
             calibration,"--output",output/"vectors"],output/"c2-vectors.log")
    vectors=read(output/"vectors/summary.json")
    require(vectors["status"]=="PASS" and (vectors["vectors_passed"],vectors["subcases_passed"])==(24,35),
            "Frozen C2 vectors")
    execute(C2/"tests/check_inherited.py",["--calibration",calibration,"--output",output/"inherited"],output/"inherited.log")
    legacy=read(output/"inherited/replay_comparison.json")
    require(legacy["status"]=="PASS" and (legacy["official_checks"],legacy["effective_assertions"])==(29997,429),
            "Frozen RC2.7 inheritance")
    print("G3 actual replay verified: RC2.7 29,997 checks and 429 effective assertions; C2 24 vectors and 35 subcases")


def integration(module,output):
    # A failed new attempt must not leave an older aggregate PASS at this path.
    (output/"integration_report.json").unlink(missing_ok=True)
    modules=read(MODULES)
    ids=[m["module_id"] for m in modules]
    require(ids==["C2","W4","M1-V2","M1-V1","R1"] and len(set(ids))==len(ids),"Integration routing inventory")
    require(not module or module in ids,"Unknown module")
    binding_path=ROOT/"infra/trusted_binding.json"
    if binding_path.exists():
        binding=read(binding_path)
        require(binding["schema"]=="E1_TRUSTED_BINDING_V1","Unsupported trusted binding")
        candidate_sha,verifier_sha=binding["candidate_sha"],binding["verifier_sha"]
        required=set(binding["required_modules"])
        require(required<=set(ids),"Unknown trusted module binding")
        scope=binding["verifier_source"]
    else:
        # Reports name commits, so local checks must use committed source and
        # verifier bytes. Unit tests remain available before committing.
        dirty=subprocess.check_output(["git","status","--porcelain","--untracked-files=all"],cwd=ROOT)
        require(not dirty,"Commit verification inputs before creating a commit-bound integration report")
        candidate_sha=verifier_sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        required={m["module_id"] for m in modules if m["status"]=="IMPLEMENTED"
                  or any((ROOT/p).exists() for p in m["source_paths"])}
        scope="LOCAL_COMMITTED_TREE"
    require(bool(required),"No implemented modules were verified")
    selected=[m for m in modules if m["module_id"]==module] if module else [m for m in modules if m["module_id"] in required]
    require(not module or module in required,"Module is not implemented; verification unavailable")
    reports=[]
    for m in selected:
        require(set(m["depends_on"])<=required,"Required module dependency is absent")
        if binding_path.exists():
            row=next((r for r in binding["modules"] if r["module_id"]==m["module_id"]),None)
            require(row and row["source_inventory"]==source_inventory(ROOT,m["source_paths"]),
                    "Candidate source differs from the trusted Git snapshot")
        verified=verify_module(m,ROOT,ROOT,output,candidate_sha,verifier_sha)
        report_path=verified["path"]
        reports.append({"module_id":m["module_id"],"status":"PASS",
                        "report":report_path.relative_to(output.resolve()).as_posix(),
                        "sha256":verified["sha256"]})
        if m["module_id"]=="C2":
            # Preserve the original CLI smoke-log location for existing callers.
            case=report_path.parent/"cases/C2.S03.same_grade_preference"
            (output/"c2-integration.log").write_bytes((case/"stdout.json").read_bytes()+(case/"stderr.txt").read_bytes())
    summary={"schema":"E1_INTEGRATION_REPORT_V1","candidate_sha":candidate_sha,"verifier_sha":verifier_sha,
             "scope":scope,"status":"PASS","modules":reports,
             "not_implemented":[m["module_id"] for m in modules if m["module_id"] not in required]}
    (output/"integration_report.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("G4 verified implemented module route(s): "+", ".join(m["module_id"] for m in selected))
    pending=summary["not_implemented"]
    if pending and not module:
        print("Reserved module routes, not tested: "+", ".join(pending))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("manifest","tree","context","seed","restore","semantics","regression","integration"))
    p.add_argument("--assets",type=Path)
    p.add_argument("--run-evidence",type=Path)
    p.add_argument("--prepared",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--module")
    a=p.parse_args()
    try:
        require(a.run_evidence is None or a.command == "context", "Private run evidence is checked by context")
        if a.output:
            a.output.mkdir(parents=True,exist_ok=True)
        {
            "manifest":make_manifest,
            "tree":integrity_tree,
            "context":lambda: print(json.dumps(project_context(evidence=a.run_evidence), ensure_ascii=False, indent=2)),
            "seed":lambda: seed_assets(a.assets),
            "restore":lambda:restore_inputs(a.assets,a.prepared,a.output),
            "semantics":lambda:boundaries(a.prepared,a.output),
            "regression":lambda:regress(a.prepared,a.output),
            "integration":lambda:integration(a.module,a.output),
        }[a.command]()
    except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
        print(f"{a.command}: {exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
