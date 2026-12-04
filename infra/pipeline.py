"""Run E1 integrity, semantic, frozen regression and integration gates."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen
from state_validation import validate_projection, validate_state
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
    # Keep the bootstrap authorization boundary until the trusted workspace
    # gate is enabled. Historical migration provenance is no longer the current
    # state schema; the projection validator owns this binding.
    validate_projection((ROOT/"03_STATE.json").read_bytes(), (ROOT/"infra/state_projection.json").read_bytes())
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


def semantic(state=None):
    state=read(ROOT/"03_STATE.json") if state is None else state
    validate_state(state)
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
    p.add_argument("command",choices=("manifest","tree","seed","restore","semantics","regression","integration"))
    p.add_argument("--assets",type=Path)
    p.add_argument("--prepared",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--module")
    a=p.parse_args()
    try:
        if a.output:
            a.output.mkdir(parents=True,exist_ok=True)
        {
            "manifest":make_manifest,
            "tree":integrity_tree,
            "seed":lambda: seed_assets(a.assets),
            "restore":lambda:restore_inputs(a.assets,a.prepared,a.output),
            "semantics":lambda:boundaries(a.prepared,a.output),
            "regression":lambda:regress(a.prepared,a.output),
            "integration":lambda:integration(a.module,a.output),
        }[a.command]()
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"{a.command}: {exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
