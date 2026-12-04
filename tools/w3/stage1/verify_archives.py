"""Reconstruct the sealed W3 inputs from archived originals, never from projections."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile


HISTORICAL = {
    "D023": "initial_review_seal_D023.json",
    "D024": "round2_review_seal_D024.json",
    "D025": "round2_retry_seal_D025.json",
    "D026": "round3_review_seal_D026.json",
    "D027": "round4_review_seal_D027.json",
}
W3 = "deliveries/W3/W3_CODEX_ENGINEER_03_001"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def verify(blob, digest, size=None):
    require(sha256(blob).hexdigest() == digest, f"SHA-256 mismatch, expected {digest}")
    require(size is None or len(blob) == size, f"Byte-count mismatch for {digest}")
    return blob


def checked_zip(blob, stack):
    archive = stack.enter_context(ZipFile(BytesIO(blob)))
    require(len(archive.namelist()) == len(set(archive.namelist())) and archive.testzip() is None,
            "Duplicate or corrupt ZIP member")
    return archive


def verify_members(archive, expected_count):
    files = json.loads(archive.read("submission_manifest.json"))["files"]
    require(len(files) == expected_count == len({item["path"] for item in files}), "Manifest coverage")
    for item in files:
        verify(archive.read(item["path"]), item["sha256"], item["bytes"])


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(main, professional, dispatch, coord, out):
    main_w3 = main / W3
    state = json.loads((main / "03_STATE.json").read_bytes())
    require(state["state_revision"] == 23 and state["semantic_version"] == "0.2.0", "Revision 23 required")
    handoff = json.loads((main / "deliveries/COMMAND/CTRL-E1-003_HANDOFF_001/handoff_record.json").read_bytes())
    require(handoff["decision_id"] == "D029" and handoff["published_revision"] == 22
            and handoff["authority"] == "USER_AUTHORIZATION"
            and handoff["previous_commander_session"].startswith("CTRL-E1-002：")
            and handoff["current_commander_session"] == "CTRL-E1-003", "D029 authority mismatch")
    checkpoint = json.loads((main_w3 / "round5_unblinding_checkpoint_D030.json").read_bytes())
    require(checkpoint["decision_id"] == "D030" and checkpoint["state_revision"] == 23, "D030 mismatch")
    original_coord = json.loads((main_w3 / "archive_reference.json").read_bytes())["coordinator"]
    verify((professional / "coordinator.zip").read_bytes(), original_coord["sha256"], original_coord["bytes"])

    mapping = json.loads((coord / "anonymous_mapping.json").read_bytes())
    config = json.loads((coord / "recalculation_config.json").read_bytes())
    ref = config["reference"]
    verify((coord / "sealed/reference_judgments.json").read_bytes(), ref["judgments_sha256"])
    verify((coord / "sealed/REFERENCE_SEAL.json").read_bytes(), ref["seal_sha256"])
    packs = {p["package_id"]: p for p in mapping["rounds"]}
    intake_path = main_w3 / "round5_raw_intake.json"
    require(intake_path.read_bytes() == (professional / intake_path.name).read_bytes()
            == (dispatch / intake_path.name).read_bytes(), "D030 intake mirrors differ")
    intake = json.loads(intake_path.read_bytes())
    require(intake["archived_by"] == handoff["current_commander_session"]
            and intake["baseline_revision"] == handoff["published_revision"], "D030 intake authority")
    (out / "recovered").mkdir(parents=True, exist_ok=True)
    seals, exclusions, archive_details, rows = [], [], [], []
    sub_reviewer = None

    def bind(decision, record, answers, receipt, seal_time, sealed_by, archive):
        seq = record["window"]
        require(answers == (dispatch / "w3_verified_sources" / decision / seq / "answers.json").read_bytes()
                and receipt == (dispatch / "w3_verified_sources" / decision / seq / "receipt.json").read_bytes(),
                f"Projection bytes differ from escrow {decision}/{seq}")
        document, submitted = json.loads(answers), json.loads(receipt)
        reviewer = document["reviewer"]
        pack = packs[record["package_id"]]
        digest = record["answers_sha256"]
        require(pack["window"] == seq and record["package_sha256"] == pack["sha256"]
                == document["material_package_sha256"], f"Invalid package chain {decision}/{seq}")
        cases = {c["case_id"]: c for c in pack["cases"]}
        actual = {a["case_id"]: a for a in document["answers"]}
        require(len(cases) == len(actual) == len(document["answers"]) and set(actual) == cases.keys(),
                f"Coverage mismatch {decision}/{seq}")
        sent = record.get("submitted_at", submitted.get("submitted_at"))
        instant = lambda value: datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(instant(sent) == instant(submitted["submitted_at"]) and instant(sent) <= instant(seal_time),
                f"Submission/seal chronology mismatch {decision}/{seq}")
        archive_path = Path("recovered") / decision / seq
        directory = out / archive_path
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "answers.json").write_bytes(answers)
        (directory / "receipt.json").write_bytes(receipt)
        seals.append({"package_id": pack["package_id"], "window": seq, "package_sha256": pack["sha256"],
                      "answers_path": str(archive_path / "answers.json"), "answers_sha256": digest,
                      "receipt_path": str(archive_path / "receipt.json"), "receipt_sha256": record["receipt_sha256"],
                      "submitted_at": sent, "sealed_at": seal_time, "sealed_by": sealed_by,
                      "decision": decision, "archive": archive, "reviewer": reviewer})
        for case_id, case in cases.items():
            a = actual[case_id]
            pair = {m["anonymous_material_id"]: m["material_id"] for m in case["works"][:2]}
            grades = a["single_work_judgments"]
            require(a["task_version"] == "1.0.0" and a["material_versions"] == dict.fromkeys(pair, "1.0.0")
                    and len(grades) == 2 and {g["material_id"] for g in grades} == pair.keys()
                    and all(g["axis"] == "V5-Q2" and g["evidence_stage"] == "PROTOTYPE"
                            and ((type(g["grade"]) is int and 0 <= g["grade"] <= 3)
                                 or g["grade"] in ("U", "NA")) for g in grades), f"Single-work binding {case_id}")
            require(a["chosen_material_id"] is None or a["chosen_material_id"] in pair, f"Pair choice {case_id}")
            owner = reviewer
            raw_choice = pair.get(a["chosen_material_id"])
            reference = config["families"][case["family_id"]]["test_conditions"][case["condition"]]
            require(reference["source_case_id"] == case["source_case_id"], f"Condition mapping {case_id}")
            if sub_reviewer and case_id == sub_reviewer["case_id"]:
                require(a == sub_reviewer["answer"], "Independent response differs from the integrated case")
                owner = sub_reviewer["reviewer"]
            rows.append({"window": seq, "round": pack["round"], "package_id": pack["package_id"],
                         "case_id": case_id, "family_id": case["family_id"], "condition": case["condition"],
                         "source_case_id": case["source_case_id"], "answers_sha256": digest,
                         "owner": owner, "owner_kind": "ROUND_REVIEWER" if owner is reviewer else "INDEPENDENT_SUBREVIEWER",
                         "single_work_judgments": grades, "choice_source_material": raw_choice,
                         "frozen_reference_material": reference.get("reference_material_id")})

    for decision, filename in HISTORICAL.items():
        seal_blob = (main_w3 / filename).read_bytes()
        require(seal_blob == (professional / "historical_seals" / filename).read_bytes(), f"{decision} seal mirror")
        seal = json.loads(seal_blob)
        refdata = seal.get("archive_reference", {})
        name = refdata.get("filename", seal.get("archive_filename"))
        digest = refdata.get("sha256", seal.get("archive_sha256"))
        size = refdata.get("bytes", seal.get("archive_bytes"))
        with ExitStack() as stack:
            archive = checked_zip(verify((professional / "originals" / f"{decision}.zip").read_bytes(),
                                         digest, size), stack)
            archive_details.append({"decision": decision, "registered_archive": name, "sha256": digest,
                                    "bytes": size, "seal_sha256": sha256(seal_blob).hexdigest()})
            for record in seal.get("sealed_rounds", seal.get("sealed_round_attempts", [])):
                seq = record["window"]
                source = archive
                inner = None
                if decision in ("D025", "D026", "D027"):
                    nested = f"{seq}/original_submission.zip" if decision == "D027" else record["submission_zip"]
                    inner = checked_zip(verify(archive.read(nested), record["submission_zip_sha256"],
                                               record["submission_zip_bytes"]), stack)
                    if decision == "D025":
                        source = inner
                a = verify(source.read(record["answers_path"]), record["answers_sha256"], record["answers_bytes"])
                r = verify(source.read(record["receipt_path"]), record["receipt_sha256"], record["receipt_bytes"])
                if inner and source is not inner:
                    require(inner.read(Path(record["answers_path"]).name) == a
                            and inner.read(Path(record["receipt_path"]).name) == r, "Nested mirrors differ")
                if decision == "D024":
                    exclusions.append({"decision": decision, "counted": False, "sealed_record": record})
                    continue
                if decision == "D026" and seq == "05":
                    attr = record["reviewer_attribution"]
                    sub_raw = verify(archive.read("05/records/case13_independent_answer.json"), attr["subagent_raw_sha256"])
                    sub_context = verify(archive.read("05/records/case13_independent_context.json"), attr["subagent_context_sha256"])
                    require(inner.read("records/case13_independent_answer.json") == sub_raw, "Nested sub-review differs")
                    ctx = json.loads(sub_context)
                    sub_reviewer = {"case_id": attr["case_id"], "answer": json.loads(sub_raw),
                                    "reviewer": ctx["reviewer"], "scope_sha256": ctx["review_input_scope_sha256"],
                                    "answer_sha256": attr["subagent_raw_sha256"],
                                    "context_sha256": attr["subagent_context_sha256"]}
                    require(ctx["case_id"] == sub_reviewer["answer"]["case_id"] == attr["case_id"], "Sub-review case")
                bind(decision, record, a, r, record.get("sealed_at", seal["sealed_at"]),
                     record.get("sealed_by", seal.get("sealed_by")), name)

    last_dispatch = json.loads((main_w3 / "round5_dispatch_D027.json").read_bytes())["packages"]
    for key, record in intake["round5"].items():
        seq = key.split("-")[0]
        name = record["filename"]
        with ExitStack() as stack:
            archive = checked_zip(verify((professional / "originals" / name).read_bytes(),
                                         record["submission_sha256"], record["submission_bytes"]), stack)
            verify_members(archive, record["manifest_members_verified"])
            dispatched = last_dispatch[seq]
            require(record["package_id"] == dispatched["package_id"] and record["material_sha256"] == dispatched["sha256"],
                    "D027 fifth-round dispatch binding")
            restore = [name for name in archive.namelist() if name.endswith("restore_v2.json")]
            require(len(restore) == 1, "Fifth-round restore manifest")
            verify(archive.read(restore[0]), dispatched["restore_manifest"]["sha256"])
            a = verify(archive.read(record["answers_path"]), record["answers_sha256"], record.get("answers_bytes"))
            r = verify(archive.read(record["receipt_path"]), record["receipt_sha256"], record.get("receipt_bytes"))
            bind("ROUND5", {**record, "window": seq, "package_sha256": record["material_sha256"]},
                 a, r, intake["archived_at"], intake["archived_by"], name)
            archive_details.append({"decision": "D030", "registered_archive": name,
                                    "sha256": record["submission_sha256"], "bytes": record["submission_bytes"]})
    require(len(seals) == len({s["reviewer"]["fresh_context_id"] for s in seals}) == 10, "Round context coverage")
    require(len(exclusions) == 2 and sum(x["owner_kind"] == "INDEPENDENT_SUBREVIEWER" for x in rows) == 1,
            "Historical exceptions")
    totals = Counter(row["window"] for row in rows)
    for window in ("05", "06"):
        own = [r for r in rows if r["window"] == window]
        require(len(own) == len({r["source_case_id"] for r in own}) == 92
                and len({r["family_id"] for r in own}) == 24, f"Sequence coverage {window}")
    save(out / "sealed_rounds.json", {"sealed_rounds": seals})
    save(out / "archive_verification.json", {"archives": archive_details, "excluded": exclusions,
         "rounds": seals, "inputs": dict(totals), "single_work_judgments": sum(len(r["single_work_judgments"]) for r in rows),
         "independent_subreview": {k: v for k, v in sub_reviewer.items() if k != "answer"},
         "platform_attested": False, "round_package_index_sha256": sha256((coord / "round_packages.json").read_bytes()).hexdigest()})
    save(out / "actual_ownership_and_raw_directions.json", rows)
    print(f"{len(seals)} sealed rounds, {len(rows)} input bindings, 368 single-work bindings, 2 excluded archived attempts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("main", "professional", "dispatch", "coord", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
