"""Explicit projections from accepted W1/W2 records. Source records are read only."""
from copy import deepcopy
from .engine import actor_provenance, numeric_grade, professional_record
from .sources import require


def original_pair(ref, sources):
    raw = sources.get(ref)
    doc = sources.get({**ref, "pointer": ""})
    family = doc["family_id"]
    materials = {str(m["material_id"]).rsplit("-", 1)[-1]: m for m in doc["materials"]
                 if m["source_type"] == "EVALUATION_VARIANT"}
    a, b = (raw[k] for k in ("variant_a", "variant_b"))
    ids = [f"{family.rsplit('-', 1)[-1]}-{v}" for v in (a, b)]
    grades = [raw["grade_a"], raw["grade_b"]]
    require(all(numeric_grade(score) for score in grades), "Unexpected W1 numeric grade")
    preference = raw["preference"]
    return {"raw": deepcopy(raw), "document": doc, "family_id": family, "source_ref": ref,
            "material_ids": ids, "source_variant_ids": [a, b], "materials": [materials[a], materials[b]],
            "preference": ids[[a, b].index(preference)] if preference in (a, b) else None,
            "raw_preference": preference, "grades": grades, "same_grade": grades[0] == grades[1],
            "case_scope": "W1_REFERENCE"}


def adapt_pair(record, sources):
    value = deepcopy(record)
    judgment = value["judgment"]
    bind = judgment["grade_binding"]
    comp = value["comparison"]
    variants = comp["variant_refs"]
    materials = {m["material_id"]: m for m in value["materials"]}
    for name in ("task_ref", "condition_ref"):
        require(sources.get(bind[name]) == sources.get(comp[name]), f"{name} mismatch")
    for side, stable in zip(("a", "b"), variants):
        material = materials[stable["material_id"]]
        raw_material = sources.get(material["source_ref"])
        sources.document(material)
        require(stable == bind[f"material_{side}_ref"] and stable["family_id"] == value["family_id"]
                and stable["version"] == material["version"] == raw_material["version"]
                and material["evidence_stage"] == raw_material["evidence_stage"] == bind["evidence_stage"]
                and raw_material["material_id"] in (stable["material_id"], stable["material_id"].rsplit("-", 1)[-1]),
                "Material or scope mismatch")
        raw_grade = sources.get(bind[f"grade_{side}_ref"])
        grade = judgment[f"grade_{side}"]
        require(numeric_grade(grade) and type(grade) is type(raw_grade) and raw_grade == grade,
                "Original grade does not match")
    judgment["provenance"] = actor_provenance(judgment["provenance"], sources)
    raw = sources.get(judgment["provenance"]["raw_judgment_ref"])
    original_direction = raw.get("preference") if isinstance(raw, dict) else raw
    if judgment["decision_kind"] == "DIRECTIONAL":
        preference = judgment["preference"]
        require(preference in [ref["material_id"] for ref in variants]
                and original_direction in (preference, preference.rsplit("-", 1)[-1]),
                "Original judgment direction does not match")
    reading = value["expert_reading"]
    for name in ("task_source_ref", "author_tradeoff_source_ref"):
        if reading["priority_basis"].get(name):
            sources.get(reading["priority_basis"][name])
    a, b = judgment["grade_a"], judgment["grade_b"]
    return {"source_semantic_version": value["semantic_version"], "semantic_version": "0.2.0",
            "comparison": comp, "expert_reading": reading, "judgment": judgment, "family_id": value["family_id"],
            "case_id": value["case_id"], "numeric_same_grade": a == b, "delta_primary": b - a}


def adapt_candidate(record, sources):
    ids = [row["material_id"] for row in record["candidate_scope"]]
    selected = record["selected_material_ids"]
    summary = {**record, "material_ids": ids, "decision_kind": record["recommendation_kind"],
               "preference": selected[0] if len(selected) == 1 else None}
    require(set(selected) <= set(ids), "Candidate selection outside material scope")
    source = sources.get(record["source_recommendation_ref"])
    require(source["family_id"] == record["family_id"], "Candidate recommendation family mismatch")
    source_selection = source.get("default_recommended_candidates")
    if source_selection is not None:
        require(list(source_selection) == selected or list(source_selection) == [x.rsplit("-", 1)[-1] for x in selected],
                "Candidate selection differs from its source")
    for ref in [record["task_ref"], record["constraint_registry_ref"],
                *record["supporting_pair_refs"], *record["inherited_constraint_review_refs"]]:
        sources.get(ref)
    if summary["decision_kind"] == "CONDITIONAL":
        branches = {}
        for ref in record["supporting_pair_refs"]:
            pair = sources.get(ref)
            for branch in pair["judgment"].get("condition_branches", []):
                if branch.get("condition_ref"):
                    sources.get(branch["condition_ref"])
                prior = branches.setdefault(branch["condition"], branch["preference"])
                require(prior == branch["preference"], "Condition has two source preferences")
        summary["condition_branches"] = branches
        summary["professional_basis"] = source["current_and_changed_conditions"]
    return professional_record(summary, sources)


def adapt_review_layer(record, sources):
    """Project B rereading as a separate source layer, with its originating A seal."""
    data = deepcopy(record)
    provenance = data["provenance"]
    actor = sources.get(provenance["actor_ref"])
    seal = sources.get(provenance["phase_a_seal_ref"])
    require(actor["actor_type"] == provenance["reviewer_type"]
            and actor["actual_model_or_person"] == provenance["actual_model_or_person"]
            == seal["actual_model_or_person"], "Review actor mismatch")
    grades = {}
    for row in data["material_grades"]:
        answer = sources.get(row["source_ref"])
        original = sources.get(row["sealed_a_ref"])
        require(row["sealed_a_ref"]["sha256"] == seal["answers_sha256"]
                and original["material_id"] == row["material_id"] == answer["material_id"]
                and original["grade"] == row["sealed_a_grade"] and answer["grade"] == row["grade"]
                and answer["primary_quality_axis"] == row["axis_id"]
                and answer["evidence_stage"] == row["evidence_stage"]
                and answer["condition_ref"] == row["condition_id"], "B grade binding mismatch")
        grades[row["grade_record_id"]] = row
    for row in data["pair_records"]:
        grade_a, grade_b = (grades[key] for key in row["grade_record_ids"])
        require([grade_a["material_id"], grade_b["material_id"]] == row["materials"]
                and grade_a["grade"] == row["grade_a"] and grade_b["grade"] == row["grade_b"],
                "B pair grade binding mismatch")
        if row["preference_source_ref"]:
            require(sources.get(row["preference_source_ref"]) == row["preference"], "B pair direction mismatch")
        sources.get(row["sealed_a_ref"])
    for row in [*data["family_recommendations"], *data["condition_judgments"]]:
        sources.get(row["source_ref"])
    for row in data["revision_ledger"]:
        original = sources.get(row["sealed_a_ref"])
        revision = sources.get(row["b_revision_ref"])
        sources.get(row["b_current_record_ref"])
        if row["revision_category"] == "material_grade" and isinstance(original, dict):
            original = original["grade"]
        require(row["sealed_a_ref"]["sha256"] == seal["answers_sha256"]
                and revision["old_value"] == row["old_value"] == original
                and revision["new_value"] == row["new_value"], "Revision does not match sealed or B source")
    return data
