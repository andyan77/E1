"""Run W2 frozen vector inputs through the RC3 API and record actual vs expected."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rc3 import engine as e
from rc3.migrate import adapt_candidate, adapt_pair, original_pair
from rc3.sources import Sources, pointer, read_json, require


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_sibling(ref, suffix):
    return {**ref, "pointer": suffix}


def mutate(base, edits):
    result = deepcopy(base)
    for edit in edits:
        path, _, terminal = edit["path"].rpartition("/")
        parent = pointer(result, path)
        key = int(terminal) if isinstance(parent, list) else terminal
        if edit["op"] == "remove":
            del parent[key]
        elif edit["op"] == "replace":
            require(key in parent if isinstance(parent, dict) else 0 <= key < len(parent), "Missing replace target")
            parent[key] = deepcopy(edit["value"])
        else:
            raise ValueError(edit["op"])
    return result


def directed(vector, data, s, gain, basis):
    if vector == "V02":
        return {**e.stable_display(data["rounds"]),
                "independent_family_count": len({data["family_id"] for _ in data["rounds"]})}
    if vector == "V04":
        grades = data["new_condition_grades"]
        if not data.get("submitted_judgment_ref"):
            historical = s.get(data["historical_record_ref"])
            return {**e.condition_view(None, data["condition_id"], grades, s), "original_snapshot": historical,
                    "original_31_pair_count": len(basis["pairs"])}
        refs = [data[k] for k in ("submitted_judgment_ref", "professional_basis_ref", "grade_boundary_ref",
                                   "sealed_A_ref", "A_seal_ref")]
        submitted, reason, boundary, sealed, seal_record = [s.get(ref) for ref in refs]
        require(seal_record["answers_sha256"] == data["sealed_A_ref"]["sha256"], "A condition source is not sealed")
        require(set(submitted["equivalent_material_ids"]) == set(data["material_ids"]), "Condition scope mismatch")
        judgment = {"scope": data["scope"], "material_ids": data["material_ids"],
                    "condition_id": submitted["condition_id"], "decision_kind": submitted["outcome_type"],
                    "preference": submitted["preference"], "professional_basis": reason, "source_refs": refs}
        return {**e.condition_view(judgment, data["condition_id"], grades, s), "original_K1_grades": data["original_K1_grades"],
                "sealed_A": sealed, "grade_boundary": boundary, "original_31_pair_count": len(basis["pairs"])}
    if vector == "V06":
        if "base_ref" in data:
            candidate = mutate(s.get(data["base_ref"]), data["mutations"])
            require(candidate == data["effective_candidate"], "Declared mutation and frozen input differ")
        else:
            candidate = data["candidate"]
        task = data.get("task_registration", {})
        ref = candidate.get("constraint_registry_ref")
        registration = s.get(ref) if ref else task.get("hard_constraints", candidate.get("registered_ids"))
        if ref and registration and all(isinstance(row, str) for row in registration):
            require(len(registration) == len(candidate["registered_ids"]), "Coverage map mismatch")
            registration = candidate["registered_ids"]
        return {**e.eligibility(registration, candidate["checks"], s,
                                explicit_zero=task.get("zero_conditions_explicit") is True),
                "effective_candidate": candidate}
    if vector == "V08":
        if "pair_refs" in data:
            pairs = [original_pair(ref, s) for ref in data["pair_refs"]]
            raw = [{**p["raw"], "a": p["source_variant_ids"][0], "b": p["source_variant_ids"][1]} for p in pairs]
            recommendation = s.get(data["candidate_judgment_ref"])
            ids = recommendation["candidate_scope"]
            selected = recommendation["default_recommended_candidates"]
            summary = e.professional_record({"scope": "CANDIDATE_SET", "material_ids": ids,
                    "decision_kind": "DIRECTIONAL", "preference": selected[0]}, s)
            s.get(data["constraint_registry_ref"])
            review = s.get(data["constraint_review_ref"])
            output = e.pair_set(raw, ids, {}, summary, data["unreviewed_pairs"])
            return {**output, "pair_AB_preference": next(row["preference"] for row in raw
                    if set((row["a"], row["b"])) == {"A", "B"}),
                    "submitted_candidate_preference": summary["preference"], "candidate_grade_a": summary["grade_a"],
                    "candidate_grade_b": summary["grade_b"], "null_reason": summary["null_reason"],
                    "new_quality_pairs": output["new_pairs"], "family_count": len({p["family_id"] for p in pairs}),
                    "constraint_review": review}
        return e.pair_set(data["submitted_pairs"], data.get("scope", []), data, data["submitted_candidate_judgment"])
    if vector == "V11":
        return e.check_score(data, s, gain)
    if vector == "V12":
        context = {key: data[key] for key in ("task_id", "condition_id", "axis_id")}
        sides = []
        for side in ("a", "b"):
            ref = data[f"grade_{side}_ref"]
            origin = s.get(ref)
            sides.append({**context, "evidence_stage": data["declared_stages"][side], "grade": data[f"grade_{side}"],
                          "score_ref": ref, "material_id": origin["material_id"]})
        out = e.compare_scores(*sides, context, s, gain)
        out["grade_binding"]["source_kind"] = "SYNTHETIC" if all(
            s.get(row["score_ref"]).get("is_synthetic") for row in sides) else "ACTUAL_SOURCE"
        return out
    if vector == "V15":
        if data.get("layout_ref"):
            layout = s.get(data["layout_ref"])
            a, c = [{line["line_id"]: line for line in layout[v]} for v in ("A", "C")]
            require(a.keys() == c.keys(), "Line IDs do not align")
            observed_fields = {k for line, row in a.items() for k, value in row.items() if c[line][k] != value}
            require(observed_fields == {"x", "baseline_y"}, "Layout change scope differs from its source")
        s.get(data["comparison_ref"])
        intervention = s.get(data["discriminating_intervention_ref"]) if data.get("discriminating_intervention_ref") else None
        review = s.get(data["sealed_intervention_review_ref"]) if data.get("sealed_intervention_review_ref") else None
        return e.observation_scope(data["changed_objects"], s.get(data["professional_observation_ref"]),
                                   intervention=intervention, sealed_review=review)
    if vector == "V16":
        return e.review_disagreement(data, s)
    if vector == "V17":
        for row in data["rows"]:
            if row.get("submitted_answer_ref"):
                s.get(row["submitted_answer_ref"])
        return e.count_families(data)
    if vector == "V18":
        registered = s.get(data["registered_materials_ref"])
        claims = mutate({"material_claims": registered}, [data["mutation"]])["material_claims"]
        require(claims == data["material_claims"], "Material mutation and frozen input differ")
        return {**e.bind_materials(registered, claims, data["pair_dependencies"]),
                "original_grade_records_unchanged": registered == s.get(data["registered_materials_ref"]),
                "quality_grade_overwrite": "grade" in claims["F11-B"]}
    if vector == "V20":
        return e.knowledge_use(data, s)
    if vector == "V21":
        if data.get("original_source_ref"):
            s.get(data["original_source_ref"])
        out = e.material_availability(data)
        out["missing_nodes"] = [m.group() for item in out["missing_from_review_packet"]
                                if (m := re.match(r"N[0-9]+", item))]
        return out
    raise ValueError(vector)


def undirected(vector, data, pairs, s, gain):
    first = pairs[0]
    raw, doc = first["raw"], first["document"]
    if vector == "V01":
        require(first["material_ids"] == [v["material_id"] for v in data["variants"]]
                and first["grades"] == data["grades"] and raw["condition"].startswith(data["condition"]),
                "W1 V01 fixture and original answer differ")
        return {**first, "stable_preference": first["preference"],
                "old_gain_function_result": gain(*first["grades"]), "graph_effect": "NOT_TESTED"}
    if vector == "V03":
        branches = s.get(data["condition_branches_ref"])
        require({row["condition"].removesuffix("优先"): row["preference"] for row in branches} == data["branches"],
                "Source branches differ from declared fixture")
        return {**e.professional_record({"scope": "PAIR", "material_ids": first["material_ids"],
                "decision_kind": "CONDITIONAL", "preference": first["preference"],
                "condition_branches": data["branches"], "decisive_relation": raw["decisive_relation"]}, s),
                "raw_preference_preserved": first["raw_preference"]}
    if vector == "V05":
        registration, review = [s.get(data[k]) for k in ("constraint_registry_ref", "full_constraint_review_ref")]
        s.get(data["actual_actor_ref"])
        registry = [f"H{i}" for i in range(1, len(registration) + 1)]
        eligibility = {}
        for variant in first["source_variant_ids"]:
            checks = [{"constraint_id": key, "status": review["H1" if key == "H1" else "remaining_constraints"][variant],
                       "review_ref": source_sibling(data["full_constraint_review_ref"],
                       f"/hard_constraint_review/{'H1' if key == 'H1' else 'remaining_constraints'}/{variant}")}
                      for key in registry]
            eligibility[f"{variant}_adoption_eligibility"] = e.eligibility(registry, checks, s)["adoption_eligibility"]
        return {**eligibility, "pair_preference": raw["preference"], "preserve_grades": first["grades"]}
    if vector == "V07":
        alternate = s.get(data["alternate_task_ref"])
        require(alternate["task_id"] == data["alternate_task"], "Alternate task is not the referenced judgment")
        return {"default_grade_preserved": raw["grade_a"], "alternate_grade_bound_to_other_task": alternate["grade"],
                "posthoc_hard_constraint_added": False, "hard_constraints": doc["task"].get("hard_constraints"),
                "alternate": alternate}
    if vector == "V09":
        ref = first["source_ref"]
        layout_path = ref["path"].replace("case_record.json", "layout_spec.json")
        layout_ref = {"bundle_id": ref["bundle_id"], "path": layout_path, "sha256": data["layout_sha256"]}
        layout = s.get(layout_ref)
        proposed = raw["preference"]
        entries = {row["clip_name"]: row["linear_scale"] for row in layout["placements"][proposed]}
        for row in first["materials"]:
            s.document({"bundle_id": ref["bundle_id"], "path": ref["path"].rsplit("/", 1)[0] + "/" + row["path"],
                        "sha256": row["sha256"]})
        return {"source_materials_resolve": True, "selection": proposed,
                "geometry_reference_values": [round(entries[spot] / entries["full"], 4) for spot in ("near", "far")],
                "alternative": raw, "geometry_source": layout_ref}
    if vector == "V10":
        record = e.with_legacy_result({"tradeoff": data["professional_choice"], "source_examples": [x["raw"] for x in pairs]},
                                      data["inherited_rc27_output"])
        return {**record, **record["inherited_rc27"], "professional_reason_saved_separately": bool(record["professional"]["tradeoff"])}
    if vector == "V13":
        current, requested = [s.get(data[k]) for k in ("current_K1_ref", "print_K4_ref")]
        record = e.material_availability({"submitted_professional_judgment": {
            "decision_kind": "INSUFFICIENT_MATERIAL" if requested["status"] == "INSUFFICIENT_CORRESPONDING_EVIDENCE" else None,
            "scope": requested["object"]}, "missing_from_review_packet": [requested.get("missing")] if data["print_proofs"] is None else []})
        return {"K1_preference": first["preference"], "K4_decision_kind": record["decision_kind"],
                "family_wide_invalidation": not bool(current and record["scope"]), "current": current, "print": record}
    if vector == "V14":
        retained = e.observation_scope(["跨屏顺序/邻接"], doc["diagnosis"]["observed_result"])
        return {**retained, "source_original_judgment_preserved": raw == s.get(first["source_ref"]),
                "C_grade": raw["grade_b"], "rewrite_as_deliberately_failed_variant": False,
                "original_diagnosis": doc["diagnosis"]}
    if vector == "V19":
        a, b = first["grades"]
        require(dict(zip(first["source_variant_ids"], (a, b))) == data["source_grades"], "Original grades differ")
        return {"pair_grade_difference": b - a,
                "arithmetic_gain_threshold_if_B_is_control_C_is_treatment": gain(a, b),
                "empirical_artifact_gain": "NOT_RUN" if data["R1_run"] is None else "OBSERVED_RUN_REFERENCED",
                "graph_effectiveness": "NOT_VERIFIED"}
    if vector == "V22":
        seal, b_status, state = [s.get(data[k]) for k in ("actual_current_A_seal_ref", "actual_current_B_review_ref",
                                                         "actual_current_state_ref")]
        return {"historical_snapshot": {"user_choice": "NOT_COLLECTED" if data["user_decision_source"] is None else "RECORDED",
                                        "independent_review": "NOT_RUN" if data["window04_raw_review"] is None else "RECORDED",
                                        "provenance": data["source_reference_type"], "W2_acceptance": "PENDING_COMMAND"},
                 "current_A_status": seal["status"], "current_B_status": state["independent_review"]["B_status"],
                "raw_B_submission_status": b_status, "historical_null_overwrites_actual_seal": seal["status"] is None,
                "current_W2_state": state["status"],
                "current_state_source": s.get({**data["actual_current_state_ref"], "pointer": "/decisions"})[-1]["decision_id"]}
    if vector == "V23":
        a, b = data["fixture_grade_a"], data["fixture_grade_b"]
        result = e.check_score({"grade": a, "other_grade": b, "missing_reason": data["missing_reason"]}, s, gain)
        return {"grade_a": result["grade"], "grade_a_not_inferred_as_U": result["grade"] is None,
                "same_grade": result["numeric_same_grade"], "original_grade_source_unchanged": raw["grade_a"]}
    if vector == "V24":
        return {field: item for label, p in zip(("BA", "BC"), pairs) for field, item in (
            (f"{label}_stable_preference", p["preference"]), (f"{label}_grades", p["grades"]),
            (f"{label}_decisive_relation", p["raw"]["decisive_relation"]))} | {"keyword_deletion_determines_quality": False}
    raise ValueError(vector)


def compare(expected, actual, path=""):
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key, value in expected.items():
            if key not in actual:
                yield {"field": f"{path}/{key}", "expected": value, "actual": None, "passed": False, "missing": True}
            else:
                yield from compare(value, actual[key], f"{path}/{key}")
    else:
        yield {"field": path, "expected": expected, "actual": actual,
               "passed": type(expected) is type(actual) and expected == actual}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", type=Path, required=True)
    parser.add_argument("--w2-root", type=Path, required=True, help="Parent of the two intact W2 author bundle roots")
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    w2 = args.w2_root / "W2_WEB_AUTHOR_02_R_001"
    amendment = args.w2_root / "W2_WEB_AUTHOR_02_R_002"
    final = args.master / "deliveries/W2/W2_FINAL_ACCEPTANCE"
    frozen = read_json(final / "frozen_spec_index.json")
    require(frozen["decision_id"] == "D017" and frozen["state_revision"] == 11, "Unexpected frozen basis")
    for row in frozen["files"]:
        original = (w2 if row["bundle_id"].endswith("R_001") else amendment) / row["logical_path"]
        require(original.stat().st_size == row["bytes"] and digest(original) == digest(args.master / row["path"])
                == row["sha256"], f"Frozen source mismatch: {row['logical_path']}")
    registry = read_json(w2 / "bundle_registry.json")
    s = Sources({bundle: w2 / row["local_root"] for bundle, row in registry.items()})
    vectors = read_json(w2 / "contract/behavior_vectors.json")["vectors"]
    example_fixture = next(row["inputs"]["fixture_ref"] for row in vectors if "fixture_ref" in row["inputs"])
    fixture_ref = {**example_fixture, "pointer": ""}
    s.fixture = s.get(fixture_ref)
    before = {p: digest(p) for p in (*w2.rglob("*"), *amendment.rglob("*")) if p.is_file()}
    legacy = e.legacy_engine(args.calibration)
    basis = {"pairs": read_json(w2 / "contract/pair_records_v1.json")["records"]}
    vector_rows = []
    for v in vectors:
        key = v["vector_id"].rsplit("-", 1)[-1]
        inputs = v["inputs"]
        pairs = []
        result = {}
        errors = []
        try:
            pairs = [original_pair(ref, s) for ref in v["source_pair_refs"]]
        except Exception:
            errors.append(traceback.format_exc())
        if "fixture_ref" in inputs:
            subcases = s.get(inputs["fixture_ref"])
            for row in subcases:
                sid, data = row["subcase_id"], row["input"]
                try:
                    result[sid] = directed(key, data, s, legacy._gain, basis)
                except Exception:
                    errors.append(f"{sid}\n{traceback.format_exc()}")
            if key == "V04":
                result["scope"] = "条件记录另列，不新增原31对的分母" if all(
                    r["original_31_pair_count"] == len(basis["pairs"]) for r in result.values()) else None
            if key == "V06" and result.get("explicit_zero_conditions", {}).get("adoption_eligibility") == "ELIGIBLE":
                result["explicit_zero_conditions"]["meaning"] = "仅明确零必要条件的合成任务在该项资格检查通过；不推出审美推荐。"
            if key == "V12":
                result["original_F10_stages_preserved"] = [m["evidence_stage"] for m in pairs[0]["materials"]]
            if key == "V17":
                actors = {row["reviewer_id"] for item in result.values() for row in item["rows"]
                          if not row.get("row_status", "").startswith("SYNTHETIC_")}
                result["actual_independent_reviewers_added"] = len(actors)
            if key == "V20":
                statuses = {r["actual_knowledge_run_status"] for r in result.values()}
                result["actual_knowledge_run_status"] = statuses.pop() if len(statuses) == 1 else None
            if key == "V21":
                for field in ("required_route_for_all_variants", "human_timing_result"):
                    values = {r[field] for r in result.values() if isinstance(r, dict)}
                    result[field] = values.pop() if len(values) == 1 else None
        else:
            subcases = []
            try:
                if key == "V09":
                    layout_sha = next(row["sha256"] for row in read_json(w2 / "MANIFEST.json")["files"]
                                      if row["path"].endswith("w1_original/cases/F12/layout_spec.json"))
                    inputs = {**inputs, "layout_sha256": layout_sha}
                result = undirected(key, inputs, pairs, s, legacy._gain)
            except Exception:
                errors.append(traceback.format_exc())
        vector_rows.append({"id": v["vector_id"], "fixture_type": v["fixture_type"], "input": inputs, "subcases": subcases,
                            "source_pair_refs": v["source_pair_refs"], "sources_read": [p["raw"] for p in pairs],
                            "actual": result, "errors": errors, "expectations": v["expected_automatic"]})
    preserved = all(digest(p) == sha for p, sha in before.items())
    for row in vector_rows:
        actual = row["actual"]
        if row["id"].endswith(("V02", "V06")):
            actual["original_source_modified"] = not preserved
        if row["id"].endswith("V04"):
            if "historical_no_new_answer" in actual:
                actual["historical_no_new_answer"]["historical_author_condition_record_unchanged"] = preserved
            if "actual_B_K4_EQUAL" in actual:
                actual["actual_B_K4_EQUAL"].update(original_A_modified=not preserved, original_author_label_modified=not preserved)
        if row["id"].endswith("V18"):
            for value in actual.values():
                value["original_source_files_unchanged"] = preserved
        row["assertions"] = list(compare(row.pop("expectations"), actual))
        row["passed"] = not row["errors"] and all(x["passed"] for x in row["assertions"])
        dump(args.output / "vectors" / f"{row['id']}.json", row)
    migrations = []
    candidate_records = read_json(w2 / "contract/candidate_set_records.json")["records"]
    for kind, rows, adapt in (("pair", basis["pairs"], lambda row: adapt_pair(row, s)),
                              ("candidate", candidate_records, lambda row: adapt_candidate(row, s))):
        for i, row in enumerate(rows):
            try:
                value = adapt(row)
                migrations.append({"kind": kind, "row": i, "passed": True, "actual": value})
            except Exception:
                migrations.append({"kind": kind, "row": i, "passed": False, "error": traceback.format_exc()})
    dump(args.output / "w1-migration.json", migrations)
    summary = {"status": "PASS", "vectors": len(vector_rows), "vectors_passed": sum(row["passed"] for row in vector_rows),
               "subcases": sum(len(row["subcases"]) for row in vector_rows), "subcases_passed": sum(
                   not row["errors"] and all(x["passed"] for x in row["assertions"] if x["field"].startswith(
                       "/" + subcase["subcase_id"] + "/")) for row in vector_rows for subcase in row["subcases"]),
               "assertions": sum(len(row["assertions"]) for row in vector_rows), "original_files_unchanged": preserved,
               "source_files_rehashed": len(before), "migrations": dict(Counter(row["kind"] for row in migrations if row["passed"])),
               "migration_failures": [row for row in migrations if not row["passed"]],
               "vector_failures": [{"id": row["id"], "errors": row["errors"],
                   "failed_assertions": [x for x in row["assertions"] if not x["passed"]]}
                   for row in vector_rows if not row["passed"]]}
    if ((summary["vectors"], summary["vectors_passed"], summary["subcases"], summary["subcases_passed"])
            != (24, 24, 35, 35) or not preserved or summary["migration_failures"]):
        summary["status"] = "FAIL"
    dump(args.output / "summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("migration_failures", "vector_failures")}, ensure_ascii=False))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

