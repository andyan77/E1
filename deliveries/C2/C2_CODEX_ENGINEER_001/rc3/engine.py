"""Record and check RC3 relationships without deriving professional opinions."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from itertools import combinations
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import importlib.util
from pathlib import Path

from .sources import ContractError, require

VERSION = "E1_RC3_EXTENSION_1.0.1"
SEMANTIC_VERSION = "0.2.0"


def numeric_grade(value):
    return type(value) is int and 0 <= value <= 3


def stable_display(rounds):
    preferences, grades = [], []
    for row in rounds:
        display, scores = row["display"], row["raw_grades_by_label"]
        require(set(display) == set(scores) == {"L", "R"} and len(set(display.values())) == 2,
                "Expected two distinct display materials and two tied score labels")
        require(all(numeric_grade(score) or score == "U" or score is None for score in scores.values()),
                "Invalid display score or unbound NA")
        preferences.append(display[row["raw_answer_label"]])
        grades.append({material: scores[label] for label, material in display.items()})
    require(bool(rounds) and all(set(g) == set(grades[0]) for g in grades),
            "A display-swap series must compare the same materials")
    return {"normalized_preferences": preferences, "grades_by_material_each_round": grades,
            "direction_stable": len(set(preferences)) == 1}


def bind_materials(registry, claims, dependencies, sources=None):
    validity = {}
    for name, claim in claims.items():
        original = registry.get(name, {})
        keys = ("material_id", "version", "sha256")
        matches = all(claim.get(k) is not None and claim[k] == original.get(k) for k in keys)
        if "family_id" in original:
            matches = matches and claim.get("family_id") == original["family_id"]
        if matches and sources and original.get("source_ref"):
            matches = sources.resolves(original["source_ref"])
        validity[name] = "VALID" if matches else "INVALID"
    return {"material_binding": validity, "pair_binding": {
        key: "VALID" if all(validity.get(dep) == "VALID" for dep in deps) else "INVALID"
        for key, deps in dependencies.items()}}


def check_score(data, sources, gain):
    submitted = data.get("submitted_score", {})
    grade = submitted.get("grade", data.get("grade"))
    other = data.get("other_grade")
    if grade is None:
        return {"grade": None, "numeric_same_grade": None, "pipeline_admission": True,
                "missing_reason": data.get("missing_reason")}
    if not (numeric_grade(grade) or grade in ("U", "NA")):
        return {"input_status": "INVALID_SCORE_INPUT", "coerced_grade": None,
                "pipeline_admission": False, "not_inferred_as_U": True}
    if grade == "NA":
        refs = [data.get(name) for name in ("task_ref", "applicability_registration_ref",
                                            "professional_confirmation_ref")]
        valid = all(sources.resolves(ref) for ref in refs)
        if valid:
            task, reg, confirm = [sources.get(ref) for ref in refs]
            parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
            valid = (reg["task_ref"] == confirm["task_ref"] == refs[0]
                     and confirm["registration_ref"] == refs[1]
                     and data["axis_id"] == reg["axis_id"] == confirm["axis_id"]
                     and reg["applicable"] is False and confirm["decision"] == "CONFIRMED_NOT_APPLICABLE"
                     and parse(task["registered_at"]) <= parse(reg["registered_at"])
                     <= parse(confirm["confirmed_at"]) and parse(reg["registered_at"]) < parse(data["answer_at"]))
        if not valid:
            return {"input_status": "REJECT_MISSING_APPLICABILITY_REFERENCE",
                    "numeric_same_grade": None, "pipeline_admission": False,
                    "legacy_gain_value_if_passed_directly": gain("NA", other)}
        synthetic = any(x.get("is_synthetic") is True for x in (task, reg, confirm))
        return {"format_validation": "VALID_SYNTHETIC_NA_REGISTRATION" if synthetic else "VALID_NA_REGISTRATION",
                "grade": grade, "numeric_same_grade": None, "pipeline_admission": True,
                "old_gain": gain(grade, other), "actual_review_status": "NOT_RUN" if synthetic
                else data.get("actual_review_status")}
    if grade == "U":
        require(bool(submitted.get("reason") or data.get("reason")), "U requires an evidence reason")
    if data.get("question_ref"):
        sources.get(data["question_ref"])
    args = data.get("old_gain_args", {"C": grade, "E": other})
    require(type(args["C"]) is type(grade) and args["C"] == grade and args["E"] == other,
            "Legacy gain arguments must match the submitted scores")
    return {"grade": grade, "numeric_same_grade": grade == other if numeric_grade(grade)
            and numeric_grade(other) else None, "old_gain": gain(args["C"], args["E"]),
            "pipeline_admission": True, "not_numeric_zero": type(grade) is not int}


def compare_scores(a, b, context, sources, gain):
    """Each source is checked against its own binding before comparing contexts."""
    sides = {"a": a, "b": b}
    verified = {}
    for name, side in sides.items():
        value = side.get("grade")
        ref = side.get("score_ref")
        if value is None:
            verified[name] = "NOT_RECORDED"
            continue
        if not (numeric_grade(value) or value in ("U", "NA")):
            raise ContractError(f"Invalid grade on side {name}")
        if value in ("U", "NA"):
            admission = check_score({**side, "other_grade": None}, sources, gain)
            if not admission["pipeline_admission"]:
                verified[name] = "INVALID"
                continue
        if not sources.resolves(ref):
            verified[name] = "INVALID"
            continue
        origin = sources.get(ref)
        exact = type(origin.get("grade")) is type(value) and origin["grade"] == value
        fields = ("task_id", "condition_id", "axis_id", "evidence_stage", "material_id", "version")
        exact = exact and all(origin.get(k) == side.get(k) for k in fields)
        verified[name] = "VALID" if exact else "INVALID"
    status = "COMPATIBLE"
    if "INVALID" in verified.values():
        status = "INVALID_SOURCE"
    elif "NOT_RECORDED" in verified.values():
        status = "NOT_SEPARATELY_GRADED"
    else:
        for key, reason in (("task_id", "TASK_MISMATCH"), ("condition_id", "CONDITION_MISMATCH"),
                            ("axis_id", "AXIS_MISMATCH"), ("evidence_stage", "STAGE_MISMATCH")):
            if a.get(key) != b.get(key) or (key in context and a.get(key) != context[key]):
                status = reason
                break
    ga, gb = a.get("grade"), b.get("grade")
    comparable = status == "COMPATIBLE" and numeric_grade(ga) and numeric_grade(gb)
    return {"grade_binding": {"source_validity": verified}, "comparison_compatibility": status,
            "same_stage": bool(a.get("evidence_stage")) and a.get("evidence_stage") == b.get("evidence_stage"),
            "numeric_same_grade": ga == gb if comparable else None,
            "delta_primary": gb - ga if comparable else None,
            "artifact_quality_gain": "U", "text_quality_gain": "U"}


def eligibility(registration, checks, sources, *, explicit_zero=False):
    registered = list(registration or [])
    ids = [row.get("constraint_id", row.get("id")) if isinstance(row, dict) else row for row in registered]
    require(len(ids) == len(set(ids)) and all(ids), "Constraint registry requires unique IDs")
    by_id = defaultdict(set)
    for item in checks:
        status = item["status"]
        require(status in ("MET", "CONFLICT", "UNKNOWN"), "Invalid constraint status")
        if item["constraint_id"] in ids:
            resolved = sources.resolves(item.get("review_ref"))
            by_id[item["constraint_id"]].add(status if resolved else "UNKNOWN")
    conflict = [key for key in ids if "CONFLICT" in by_id[key]]
    uncovered = [key for key in ids if by_id[key] != {"MET"} and key not in conflict]
    status = ("INELIGIBLE" if conflict else "UNRESOLVED" if uncovered
              or registration is None or (not ids and not explicit_zero) else "ELIGIBLE")
    return {"adoption_eligibility": status, "missing_or_unknown": uncovered, "conflicts": conflict,
            "observed_artifact_conflict": bool(conflict), "unconditional_adoption": False}


def professional_record(record, sources):
    """Validate direction and scope, carry professional reasons without reinterpretation."""
    item = deepcopy(record)
    scope = item["scope"]
    ids = item["material_ids"]
    kind = item["decision_kind"]
    require(scope in ("PAIR", "CANDIDATE_SET") and len(set(ids)) == len(ids)
            and (len(ids) == 2 if scope == "PAIR" else len(ids) >= 2), "Invalid judgment scope")
    require(kind in ("DIRECTIONAL", "EQUAL", "CONDITIONAL", "INSUFFICIENT_MATERIAL",
                     "REASONABLE_DISAGREEMENT"), "Invalid decision kind")
    for ref in item.get("source_refs", []):
        sources.get(ref)
    require(kind != "REASONABLE_DISAGREEMENT",
            "Reasonable disagreement requires the independent review reconciliation operation")
    if kind == "DIRECTIONAL":
        require(item.get("preference") in ids, "Preference is outside the submitted scope")
    else:
        require(item.get("preference") is None, "This judgment does not supply a single preference")
    if kind == "CONDITIONAL":
        branches = item.get("condition_branches") or {}
        choices = set(branches.values())
        require(len(choices) > 1 and choices <= set(ids), "Conditional judgment requires distinct in-scope branches")
    if kind == "EQUAL":
        require(bool(item.get("professional_basis")), "Equality requires a submitted comparison basis")
    if scope == "CANDIDATE_SET":
        require(item.get("grade_a") is None and item.get("grade_b") is None,
                "Candidate set does not carry pair grades")
        item.update(grade_a=None, grade_b=None, numeric_same_grade=None, null_reason="NOT_PAIR_SUMMARY")
    if scope == "PAIR":
        for label in ("grade_a", "grade_b"):
            score = item.get(label)
            require(score is None or numeric_grade(score) or score in ("U", "NA"), f"Invalid score: {label}")
    if item.get("reason_class"):
        require(item["reason_class"] in ("FACT", "VALUE_PRIORITY", "MATERIAL", "PROFESSIONAL_INTERPRETATION"),
                "Invalid professional reason class")
    if item.get("user_choice"):
        choice = item["user_choice"]
        if choice.get("status") == "RECORDED":
            raw_choice = sources.get(choice["source_ref"])
            require(raw_choice["material_id"] in ids and raw_choice["material_id"] == choice["material_id"]
                    and raw_choice.get("authority") in ("USER", "AUTHORIZED_DECIDER")
                    and raw_choice.get("material_version") == choice["material_version"]
                    and not raw_choice.get("is_synthetic"), "User choice requires an actual, versioned decision")
        else:
            require(not choice.get("source_ref") and not choice.get("material_id"),
                    "Uncollected user choice must not contain a selection")
    if item.get("provenance"):
        item["provenance"] = actor_provenance(item["provenance"], sources)
    return item


def evaluate_case(case, sources, gain):
    """Evaluate evidence bindings in the CASE_RECORD input while preserving its supplied judgment."""
    result = deepcopy(case)
    comparison = result["comparison"]
    judgment = result["judgment"]
    stable = comparison["variant_refs"]
    ids = [item["material_id"] for item in stable]
    require(all(item["family_id"] == result["family_id"] for item in stable), "Comparison leaves its source family")
    for name in ("task_ref", "condition_ref"):
        sources.get(comparison[name])
    by_material = {item["material_id"]: item for item in result["materials"]}
    valid = {}
    for ref in stable:
        material_id = ref["material_id"]
        material = by_material.get(material_id)
        try:
            require(material is not None and material["version"] == ref["version"], "Material version missing")
            sources.document(material)
            valid[material_id] = "VALID"
        except (ValueError, OSError, KeyError):
            valid[material_id] = "INVALID"
    professional = professional_record({**judgment, "scope": comparison["scope"], "material_ids": ids}, sources)
    result["judgment"] = professional
    derived = {"material_binding": valid}
    if comparison["scope"] == "PAIR":
        grades = judgment["grade_binding"]
        sides = []
        for label, ref in zip(("a", "b"), stable):
            side = deepcopy(grades[label])
            require(side["material_id"] == ref["material_id"] and side["version"] == ref["version"],
                    "Score is bound to another material")
            sides.append({**side, "grade": judgment.get(f"grade_{label}")})
        view = compare_scores(*sides, comparison["context"], sources, gain)
        for label, material_id in zip(("a", "b"), ids):
            if valid[material_id] == "INVALID":
                view["grade_binding"]["source_validity"][label] = "INVALID"
        if "INVALID" in view["grade_binding"]["source_validity"].values():
            view.update(comparison_compatibility="INVALID_SOURCE", numeric_same_grade=None, delta_primary=None)
        derived.update(view)
    matching_checks = judgment.get("hard_constraint_review", [])
    registry_ref = judgment.get("constraint_registry_ref")
    if registry_ref:
        registration = sources.get(registry_ref)
        derived["adoption_eligibility"] = {
            material_id: eligibility(registration, [x for x in matching_checks if x["material_id"] == material_id],
                                      sources, explicit_zero=judgment.get("zero_conditions_explicit") is True)
            for material_id in ids}
    result["derived"] = derived
    return result


def actor_provenance(provenance, sources):
    result = deepcopy(provenance)
    actor = result.get("actual_actor_ref")
    alias = result.get("actor_model_ref")
    if alias is not None:
        require(result.get("reviewer_type") == "MODEL", "actor_model_ref is a MODEL-only alias")
        if actor is not None:
            require(sources.get(alias) == sources.get(actor), "Actor references disagree")
        else:
            actor = alias
    if actor not in (None, "NOT_RECORDED"):
        result["actual_actor"] = sources.get(actor)
    result["actual_actor_ref"] = actor if actor is not None else "NOT_RECORDED"
    for name in ("raw_judgment_ref", "sealed_review_ref"):
        if result.get(name):
            sources.get(result[name])
    return result


def condition_view(judgment, context, condition_grades, sources):
    if not judgment:
        return {"auto_EQUAL": False, "new_judgment": None}
    require(judgment["condition_id"] == context, "Submitted judgment uses another condition")
    result = professional_record(judgment, sources)
    if not condition_grades or all(grade is None for grade in condition_grades.values()):
        result.update(numeric_same_grade=None, condition_grade_status="NOT_SEPARATELY_GRADED")
    return result


def pair_set(pairs, scope, context, submitted_candidate=None, explicit_unreviewed=None):
    by_context = defaultdict(dict)
    retained = {}
    for row in pairs:
        a, b, pref = row["a"], row["b"], row["preference"]
        require(a != b and (pref is None or pref in (a, b)), "Invalid pair relationship")
        require(row["pair_id"] not in retained, "Duplicate pair ID")
        retained[row["pair_id"]] = pref
        key = (row.get("task_id", context.get("task_id")), row.get("condition_id", context.get("condition_id")))
        edges = by_context[key]
        if pref is not None:
            edges.setdefault(pref, set()).add(b if pref == a else a)
    cycles = []
    for key, edges in by_context.items():
        try:
            tuple(TopologicalSorter(edges).static_order())
        except CycleError:
            cycles.append(list(key))
    if explicit_unreviewed is None and len(by_context) <= 1:
        covered = {frozenset((row["a"], row["b"])) for row in pairs}
        explicit_unreviewed = ["".join(pair) for pair in combinations(scope, 2) if frozenset(pair) not in covered]
    return {"preserved_preferences": retained, "same_condition_cycle": bool(cycles),
            "cycle_conditions": cycles, "candidate_judgment": deepcopy(submitted_candidate),
            "unreviewed_pairs": explicit_unreviewed, "automatic_total_ranking": None,
            "merged_preference": None, "new_pairs": 0}


def observation_scope(changed_objects, observation, *, intervention=None, sealed_review=None):
    change_count = len(set(changed_objects))
    supported = change_count > 0 and intervention is not None and sealed_review is not None
    return {"max_claim_scope": "ACTUAL_EDIT_COMBINATION" if change_count > 1 else "OBSERVED_EDIT",
            "causal_mechanism_supported": "REVIEW_EVIDENCE_PRESENT" if supported else "NOT_ESTABLISHED",
            "professional_observation_retained": observation is not None, "observation": deepcopy(observation),
            "single_element_causal_claim": supported and change_count == 1, "graph_contribution": "NOT_TESTED"}


def review_disagreement(data, sources):
    reviews = data["reconciled_reviews"]
    confirmation_ref = data.get("coordinator_confirmation_ref")
    if data.get("fact_correction"):
        correction = data["fact_correction"]
        for ref in correction.values():
            if isinstance(ref, dict):
                sources.get(ref)
        for row in reviews:
            sources.get(row["raw_judgment_ref"])
            sources.get(row["seal_ref"])
        require(data["coordinator_confirmation"]["fact_check"] == "CONFLICT",
                "Fact correction requires a conflict finding")
        return {"confirmation_status": "FACT_CORRECTION_REQUIRED",
                "confirmed_reasonable_disagreement": False, "original_reviews_preserved": len(reviews),
                "actual_review_status": data["actual_review_status"], "reviews": deepcopy(reviews)}
    if len(reviews) < 2 or not sources.resolves(confirmation_ref) or not all(
            sources.resolves(row.get("raw_judgment_ref")) and sources.resolves(row.get("seal_ref")) for row in reviews):
        return {"format_validation": "MISSING_REQUIRED_REFERENCES",
                "actual_REASONABLE_DISAGREEMENT_registered": False, "actual_review_status": "NOT_RUN"}
    task = sources.get(data["task_ref"])
    confirmation = sources.get(confirmation_ref)
    answers = [sources.get(row["raw_judgment_ref"]) for row in reviews]
    seals = [sources.get(row["seal_ref"]) for row in reviews]
    require(len({row["review_id"] for row in answers}) == len(reviews), "Expected distinct original answers")
    for row, answer, seal in zip(reviews, answers, seals):
        encoded = json.dumps(answer, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        require(answer["task_ref"] == data["task_ref"] and seal["raw_answer_ref"] == row["raw_judgment_ref"]
                and seal.get("sealed_before_reveal") is True
                and seal["raw_answer_sha256"] == hashlib.sha256(encoded).hexdigest()
                and datetime.fromisoformat(seal["sealed_at"].replace("Z", "+00:00"))
                < datetime.fromisoformat(seal["reference_revealed_at"].replace("Z", "+00:00")),
                "Answer, task or seal mismatch")
    positions = {json.dumps([answer.get("preference"), answer.get("grades")],
                            sort_keys=True) for answer in answers}
    supported = (len(positions) > 1 and
                 confirmation["task_ref"] == data["task_ref"] and confirmation["fact_check"] == "MATCH"
                 and confirmation["constraint_check"] == "MATCH"
                 and confirmation["interpretations_still_supported"] is True)
    synthetic = any(obj.get("is_synthetic") is True for obj in [*answers, *seals, task, confirmation])
    return {"format_validation": "VALID_SYNTHETIC_FORMAT" if synthetic else "VALID_REVIEW_FORMAT",
            "simulated_outcome": "REASONABLE_DISAGREEMENT" if synthetic and supported else None,
            "actual_REASONABLE_DISAGREEMENT_registered": supported and not synthetic,
            "actual_review_status": "NOT_RUN" if synthetic else data["actual_review_status"],
            "original_reviews_preserved": len(reviews), "reviews": deepcopy(reviews)}


def count_families(data):
    rows = data["rows"]
    require(len({row["row_id"] for row in rows}) == len(rows), "Duplicate identity row")
    ids, strata, groups = set(), set(), defaultdict(set)
    items = set(data["preregistered_test_items"])
    for row in rows:
        ids.add(row["family_id"])
        strata.add((row["task_id"], row["condition_id"]))
        if row["test_item"] in items:
            groups[(row["reviewer_id"], row["test_item"])].add(row["family_id"])
    registered = data.get("primary_comparison_registration") or {}
    outcomes = defaultdict(set)
    for row in rows:
        key = (row["reviewer_id"], row["test_item"], row["family_id"])
        if row["test_item"] in items and registered.get(row["family_id"]) == row["pair_id"]:
            if row.get("passed") is True or row.get("passed") is False:
                outcomes[key].add(row["passed"])
    return {"input_rows": len(rows), "rows": deepcopy(rows), "independent_family_count": len(ids),
            "family_count_by_reviewer_and_test_item": {"|".join(k): len(v) for k, v in groups.items()},
            "distinct_task_condition_strata": len(strata), "condition_strata": [list(k) for k in sorted(strata)],
            "family_outcome": "LIST_PAIRS_UNMERGED" if not registered else "REGISTERED_PRIMARY_COMPARISON",
            "success_count": sum(v == {True} for v in outcomes.values()) if registered else None}


def knowledge_use(data, sources, inherited=None):
    log = data.get("retrieval_log") or {}
    hit = log.get("retrieved") is True and sources.resolves(log.get("relation_ref"))
    synthetic = log.get("is_synthetic") is True
    binding = data.get("output_position_binding") or {}
    location_ok = False
    if binding and hit and binding.get("mapping") and binding.get("source_relation_ref") == log["relation_ref"]:
        output_ref, position_ref = binding.get("output_ref"), binding.get("position_ref")
        if sources.resolves(output_ref) and sources.resolves(position_ref):
            output, position = sources.get(output_ref), sources.get(position_ref)
            position_in_output = any(region == position for region in output.get("regions", {}).values())
            location_ok = bool(output.get("version") and position_in_output and position)
            synthetic = synthetic or output.get("is_synthetic") is True
    adopted = data.get("adopted_in_output") is True and location_ok
    legacy_granted = (inherited or {}).get("attribution_state") == "GAIN_ATTRIBUTABLE"
    independent_refs = all(sources.resolves(data.get(k)) for k in (
        "real_contrast", "sealed_review", "relation_chain_ref", "timeline_ref"))
    contributes = adopted and not synthetic and independent_refs and legacy_granted
    return {"retrieval_hit": ("RECORDED_SYNTHETIC" if synthetic else "RECORDED") if hit else "NOT_ESTABLISHED",
            "adoption": ("RECORDED_SYNTHETIC_POSITION_BOUND" if synthetic else "RECORDED_POSITION_BOUND")
            if adopted else "NOT_ESTABLISHED", "contribution": "ESTABLISHED" if contributes else "NOT_ESTABLISHED",
            "old_GAIN_ATTRIBUTABLE": "GRANTED" if legacy_granted else "NOT_GRANTED",
            "actual_knowledge_run_status": "NOT_RUN" if synthetic else data.get("actual_knowledge_run_status")}


def material_availability(data):
    judgment = data.get("submitted_professional_judgment") or {}
    missing = data.get("missing_from_review_packet", [])
    defect = data.get("observed_artifact_defect")
    return {"decision_kind": judgment.get("decision_kind"), "scope": judgment.get("scope"),
            "missing_from_review_packet": deepcopy(missing),
            "observed_artifact_defect": deepcopy(defect),
            "original_complete_B_declared_defective": bool(defect),
            "local_N8_observations_preserved": any(x.get("node_id") == "N8" for x in data.get("available_materials", [])),
            "finding_kind": judgment.get("finding_kind"), "auto_EQUAL": False,
            "auto_INSUFFICIENT_MATERIAL": False, "auto_U": False,
            "new_quality_score": judgment.get("score"), "new_preference": judgment.get("preference"),
            "new_common_hard_constraint": False, "required_route_for_all_variants": None, "human_timing_result": None}


def diagnostic(plan, result=None, sources=None):
    """Retain the plan and store observations against, and separately from, locked predictions."""
    data = deepcopy(plan)
    if result is None:
        return {"plan": data, "execution_status": "PLANNED_NOT_EXECUTED", "prediction_results": [],
                "new_relations": [], "new_hypotheses": []}
    require(sources is not None and plan.get("prediction_lock_ref"), "An observed result needs a locked prediction record")
    lock = sources.get(plan["prediction_lock_ref"])
    require(lock["plan_id"] == plan["plan_id"], "Prediction lock belongs to another plan")
    run = sources.get(result["run_ref"])
    require(datetime.fromisoformat(lock["locked_at"].replace("Z", "+00:00")) <
            datetime.fromisoformat(run["observed_at"].replace("Z", "+00:00")), "Prediction was not locked before observation")
    require(run["plan_id"] == lock["plan_id"], "Run belongs to another plan")
    locked = {row["prediction_id"]: row for row in lock["predictions"]}
    require(len(locked) == len(lock["predictions"]), "Duplicate locked prediction ID")
    assessed = []
    for row in result.get("prediction_results", []):
        prediction = locked[row["prediction_id"]]
        require(row["observed_relation_id"] == prediction["relation_id"] and
                row["criterion_id"] == prediction["criterion_id"], "Result does not address the locked relation and criterion")
        observation = sources.get(row["observation_ref"])
        require(row["verdict"] in ("SUPPORTED", "NOT_SUPPORTED", "NOT_DISTINGUISHED")
                and observation["relation_id"] == prediction["relation_id"]
                and observation["criterion_id"] == prediction["criterion_id"]
                and observation["run_ref"] == result["run_ref"], "Result requires an observation on the locked relation")
        assessed.append(deepcopy(row))
    require(len({row["prediction_id"] for row in assessed}) == len(assessed), "Duplicate prediction result")
    if result.get("migration_ref"):
        sources.get(result["migration_ref"])
    state = "SYNTHETIC_OBSERVED" if run.get("is_synthetic") else "OBSERVED"
    return {"plan": data, "execution_status": state, "prediction_results": assessed,
            "new_relations": deepcopy(result.get("new_relations", [])),
            "new_hypotheses": deepcopy(result.get("new_hypotheses", [])),
            "migration_ref": deepcopy(result.get("migration_ref"))}


def legacy_engine(calibration_root):
    path = Path(calibration_root) / "归因与异常" / "integration_replay.py"
    spec = importlib.util.spec_from_file_location("rc27_integration_replay", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inherited_integration(data, legacy):
    run = data.get("run", {})
    errors = [key for key in ("actual_attempts", "max_attempts")
              if key in run and run[key] is not None and (type(run[key]) is not int or run[key] < 0)]
    if errors:
        return {"input_status": "INVALID_BUDGET_INPUT", "fields": errors,
                "budget_compliant": False, "inherited_evaluation_status": "NOT_RUN"}
    return {"input_status": "ADMITTED", "inherited_evaluation_status": "EXECUTED",
            "result": legacy.evaluate_integration_fixture(data)}


def with_legacy_result(professional, inherited):
    return {"professional": deepcopy(professional), "inherited_rc27": deepcopy(inherited)}

