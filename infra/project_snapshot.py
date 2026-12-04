"""Import the engineering projection of a verified E1 Drive snapshot."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
from zipfile import ZipFile


C2 = Path("deliveries/C2/C2_CODEX_ENGINEER_001")
W2 = Path("deliveries/W2/W2_FINAL_ACCEPTANCE")
STATE_KEYS = ("task_id","owner_role","status","depends_on","accepted_submission","next_action")


def digest(path):
    with path.open("rb") as stream:
        import hashlib
        return hashlib.file_digest(stream,"sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def copy(src, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dest)


def project(source, output, handoff, master, coord, stage1, d031):
    state = load(source/"03_STATE.json")
    checked=load(handoff)
    assert checked["status"]=="PASS" and checked["state_revision"]==state["state_revision"]
    assert state["state_revision"]==24 and state["decisions"][-1]["decision_id"]=="D031"
    assert digest(master)=="fc037c99a4cf93ba10a6a3aaf78508ddb3152ea9fe9969733e9e9b43780ada7a"
    original_manifest=load(source/"MANIFEST.json")["files"]
    by_path={r["path"]:r for r in original_manifest}
    assert len(by_path)==checked["files_checked"]
    original_refs=[]
    for task in state["tasks"]:
        if task["accepted_submission"]:
            key=task["accepted_submission"]
            original_refs.append({"task_id":task["task_id"],"source_path":key,
                                  "sha256":by_path[key]["sha256"],"bytes":by_path[key]["bytes"]})
    state["tasks"]=[{k:t[k] for k in STATE_KEYS} for t in state["tasks"]]
    state["evidence_results"]=[{k:v for k,v in e.items() if k in (
        "object","result","source","scope","reviewer_type","reference_source_type")} for e in state["evidence_results"]]
    state["pending_submissions"]=[]
    save(output/"03_STATE.json",state)

    paths=[
        Path("00_START_HERE.md"),Path("01_IMPLEMENTATION_PLAN.md"),Path("02_SEMANTIC_CONTRACT.md"),Path("AGENTS.md"),
        Path("tools/verify_handoff.py"),Path("baseline/SOURCE_RECORD.json"),
        Path("deliveries/COMMAND/CTRL-E1-002_EXECUTION_HANDOFF_001/user_execution_decision_D028.json"),
        Path("deliveries/COMMAND/CTRL-E1-002_EXECUTION_HANDOFF_001/EXECUTION_HANDOFF.md"),
        W2/"C2_EXECUTION_HANDOFF.md",W2/"commander_acceptance.json",W2/"frozen_spec_index.json",
    ]
    paths.extend(p.relative_to(source) for p in (source/"templates").glob("*") if p.is_file())
    paths.extend(C2/x for x in [
        "README.md","INTERFACE.md","MIGRATION.md","ENGINEERING_REPORT.md","acceptance.json","archive_reference.json",
        "receipt.json","delivery_manifest.json","examples/same_grade.json","evidence/budget_base.json",
        "evidence/engineering_findings.json","evidence/rc27-replay-comparison.json","commander_recheck/local_inherited_timeout.stderr.txt",
        "commander_recheck/local_inherited_interrupted_command_log.json",
    ])
    for name in ("rc3","tests"):
        paths.extend(p.relative_to(source) for p in (source/C2/name).glob("*.py"))
    frozen=load(source/W2/"frozen_spec_index.json")
    for row in frozen["files"]:
        if row["logical_path"] in (
            "spec/RC3_高阶专业评测扩展规格_v1.0.1.md","spec/工程接口规格.md","spec/语义增补修订稿_v1.0.1.md",
            "contract/interface_candidate.json",
        ):
            p=Path(row["path"])
            assert digest(source/p)==row["sha256"]
            paths.append(p)
    for p in sorted(set(paths)):
        assert digest(source/p)==by_path[p.as_posix()]["sha256"]
        copy(source/p,output/p)
    store=[]
    for origin,paths_,prefix,archive in (
        (coord/"tools",("arrange.py","audit.py","recompute.py","restore.py","transport.py"),"tools/w3/d021","D021_ORIGINAL"),
        (stage1/"code",("recompute.py","recompute.diff","restore.py","restore.diff","continuation.py","verify_archives.py",
                        "run_continuation.py","check_material_geometry.py","summarize.py"),
         "tools/w3/stage1","D031_ACCEPTED_STAGE1"),
    ):
        for name in paths_:
            dest=Path(prefix)/name
            copy(origin/name,output/dest)
            store.append({"path":dest.as_posix(),"archive":archive,"sha256":digest(output/dest)})
    stage1_summary=load(d031/"receipt.json")
    hist=load(d031/"evidence/HISTORICAL_D030.json")
    assert hist["historical_result"]=="FAIL" and stage1_summary["status"]=="SUBMITTED"
    historical_link={"record":"HISTORICAL_D030","revision":24,"decision":"D031","engineering_submission_status":"SUBMITTED",
        "historical_result":"FAIL","historical_inputs":184,"reference_source_type":"MODEL",
        "key_fact_omissions":{"05":10,"06":8},"W3":"REVISION",
        "w3_candidate_status":"PENDING_COMMANDER_FREEZE","targeted_blind_dispatch":"NOT_DISPATCHED",
        "archive_sha256":digest(d031/"W3-CODEX-01_D031_001_engineering.zip"),
        "restricted_archive_access":"CTRL-E1-003 private Drive intake"}
    save(output/"infra/historical_evidence.json",historical_link)
    original={"revision":24,"decision":"D031","source_master_sha256":digest(master),
              "source_manifest_sha256":digest(source/"MANIFEST.json"),"source_handoff_files":len(by_path),
              "source_state_sha256":digest(source/"03_STATE.json"),"projected_state_sha256":digest(output/"03_STATE.json"),
              "source_retained":[by_path[p.as_posix()] for p in sorted(set(paths))],
              "accepted_bindings":original_refs,"verified_tool_archive_sources":store,
              "decision_count":len(state["decisions"]),"prior_git_history_found":False,
              "formal_publisher":"DRIVE_CTRL-E1-003","formal_cutover_authorized":False}
    save(output/"infra/migration_baseline.json",original)
    print(f"{len(set(paths))} identical source members, {len(store)} accepted W3 tool files; 31 decisions preserved")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","output","handoff","master","coord","stage1","d031"):
        p.add_argument(name,type=Path)
    project(**vars(p.parse_args()))
