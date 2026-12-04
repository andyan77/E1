"""Focused, synthetic control runs at the public C2 entry point."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rc3 import engine as e
from rc3.__main__ import execute
from rc3.migrate import adapt_review_layer
from rc3.sources import ContractError, Sources, read_json
from replay import digest, dump


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--w2-root", type=Path, required=True)
    p.add_argument("--calibration", type=Path, required=True)
    p.add_argument("--budget-base", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    rc3_root = Path(__file__).resolve().parents[1]
    args.output.mkdir(parents=True, exist_ok=False)
    w2 = args.w2_root / "W2_WEB_AUTHOR_02_R_001"
    amended = args.w2_root / "W2_WEB_AUTHOR_02_R_002"
    registry = read_json(w2 / "bundle_registry.json")
    sources = Sources({name: w2 / row["local_root"] for name, row in registry.items()})
    legacy = e.legacy_engine(args.calibration)
    baseline = read_json(args.budget_base)
    baseline_sha = digest(args.budget_base)
    cases = []
    operations = [("baseline", {}), ("integer_zero", {"actual_attempts": 0}),
                  ("equal_to_limit", {"actual_attempts": 2, "max_attempts": 2}),
                  ("over_budget", {"actual_attempts": 3, "max_attempts": 2}),
                  ("unknown", {"actual_attempts": None})]
    operations += [(f"{field}_{label}", {field: value}) for field in ("actual_attempts", "max_attempts")
                   for label, value in (("false", False), ("true", True), ("negative", -1))]
    for name, changes in operations:
        data = deepcopy(baseline)
        data["run"].update(changes)
        raw = legacy.evaluate_integration_fixture(data)
        request = args.output / f"{name}.input.json"
        dump(request, {"operation": "inherited_integration", "input": data})
        call = [sys.executable, "-X", "utf8", "-B", "-m", "rc3", str(request.resolve()), "--calibration",
                str(args.calibration.resolve())]
        process = subprocess.run(call, cwd=rc3_root, capture_output=True, encoding="utf-8")
        output = json.loads(process.stdout)
        invalid = any(type(value) is bool or value == -1 for value in changes.values())
        actual = output["result"]
        expected_budget = name in ("baseline", "integer_zero", "equal_to_limit")
        if invalid:
            passed = (process.returncode == 2 and actual["input_status"] == "INVALID_BUDGET_INPUT"
                      and actual["fields"] == list(changes) and actual["budget_compliant"] is False
                      and actual["inherited_evaluation_status"] == "NOT_RUN")
        else:
            passed = (process.returncode == 0 and actual["result"] == raw
                      and actual["result"]["budget_compliant"] is expected_budget)
        cases.append({"case": name, "passed": passed, "changes": changes, "baseline_sha256": baseline_sha,
                      "input_ref": request.name, "command": call, "exit": process.returncode,
                      "legacy_actual": raw, "status": actual["input_status"], "actual": output,
                      "stderr": process.stderr})
    dump(args.output / "budget.json", cases)

    checks = []
    def record(name, test):
        try:
            actual = test()
            checks.append({"case": name, "passed": actual["passed"], **actual})
        except Exception:
            checks.append({"case": name, "passed": False, "error": traceback.format_exc()})

    def original_b():
        path = w2 / "contract/reviewer_b_records.json"
        original = read_json(path)
        value = adapt_review_layer(original, sources)
        counts = {key: len(value[key]) for key in
                  ("material_grades", "pair_records", "family_recommendations", "condition_judgments", "revision_ledger")}
        return {"passed": list(counts.values()) == [40, 31, 12, 18, 9] and value == read_json(path),
                "counts": counts, "actor": value["provenance"]["actual_model_or_person"], "sha256": digest(path)}

    def actor_reference():
        path = w2 / "contract/candidate_set_records.json"
        row = read_json(path)["records"][11]["provenance"]
        canonical = e.actor_provenance(row, sources)
        receipt = sources.get({**row["actor_model_ref"], "pointer": ""})
        actual_source = canonical["actual_actor"]
        return {"passed": canonical["actual_actor_ref"] == row["actor_model_ref"]
                and receipt["runtime_model"] == actual_source and receipt["role"] == "WEB_AUTHOR"
                and sources.resolves(row["raw_judgment_ref"]),
                "canonical": canonical, "bound_receipt_submission_id": receipt["submission_id"]}

    def actor_negative():
        try:
            e.actor_provenance({"reviewer_type": "HUMAN", "actor_model_ref": {"fixture_pointer": "/actor"}}, sources)
        except ContractError as error:
            return {"passed": True, "error": str(error)}
        return {"passed": False}

    def plan_sources():
        p = amended / "coordinator/diagnostic_plans.json"
        plans = read_json(p)["plans"]
        views = [e.diagnostic(plan) for plan in plans]
        return {"passed": len(views) == 4 and all(row["execution_status"] == "PLANNED_NOT_EXECUTED"
                    and row["plan"]["observed_result"] is None for row in views)
                and sum(row["plan"]["planned_new_prototypes"] for row in views) == 7,
                "views": views, "source_sha256": digest(p)}

    def observed_plan(verdict, reject_wrong_relation=False):
        ref = lambda name: {"fixture_pointer": "/" + name}
        origin = "NEW-ACTION-LINE" if reject_wrong_relation else "ORIGINAL-RELATION"
        fixture = {"lock": {"plan_id": "SYN-DX", "locked_at": "2030-01-01T00:00:00Z",
                            "predictions": [{"prediction_id": "H1", "relation_id": "ORIGINAL-RELATION",
                                             "criterion_id": "RELATION-LOSS"}]},
                   "run": {"plan_id": "SYN-DX", "observed_at": "2030-01-01T00:01:00Z", "is_synthetic": True},
                   "old_evidence": {"relation_id": origin, "criterion_id": "RELATION-LOSS", "run_ref": ref("run")}}
        inputs = {"run_ref": ref("run"), "prediction_results": [{"prediction_id": "H1", "observed_relation_id": origin,
                   "criterion_id": "RELATION-LOSS", "observation_ref": ref("old_evidence"), "verdict": verdict}],
                  "new_relations": [{"relation_id": "NEW-ACTION-LINE", "benefit": "保留另一条动作线"}],
                  "new_hypotheses": [{"hypothesis_id": "H3", "question": "新关系何以成立"}]}
        plan = {"plan_id": "SYN-DX", "prediction_lock_ref": ref("lock")}
        try:
            actual = e.diagnostic(plan, inputs, Sources({}, fixture))
        except ContractError as error:
            return {"passed": reject_wrong_relation, "input": inputs, "fixture": fixture, "error": str(error)}
        return {"passed": not reject_wrong_relation and actual["prediction_results"][0]["verdict"] == verdict
                and actual["new_relations"] == inputs["new_relations"] and actual["new_hypotheses"] == inputs["new_hypotheses"],
                "plan": plan, "fixture": fixture, "input": inputs, "actual": actual}

    record("B_reassessment_read_only_layer", original_b)
    record("ENGR_N01_MODEL_original_answer_and_receipt", actor_reference)
    record("ENGR_N01_reject_HUMAN_model_alias", actor_negative)
    record("D017_current_diagnostic_plan_sources", plan_sources)
    for verdict in ("SUPPORTED", "NOT_SUPPORTED", "NOT_DISTINGUISHED"):
        record(f"original_prediction_{verdict}", lambda verdict=verdict: observed_plan(verdict))
    record("new_action_line_cannot_substitute_original_relation", lambda: observed_plan("SUPPORTED", True))
    def case_entry():
        root = args.output / "case-entry-fixture"
        root.mkdir()
        for name in ("A", "B"):
            (root / (name + ".txt")).write_text(name, encoding="utf-8")
        def score(material):
            return {"grade": 3, "material_id": material, "version": "1", "task_id": "T1",
                    "condition_id": "K1", "axis_id": "V5-Q2", "evidence_stage": "PROTOTYPE"}
        bundle = "SYN-CASE"
        fixture = root / "evidence.json"
        dump(fixture, {"task": {"task_id": "T1"}, "condition": {"condition_id": "K1"},
                       "a": score("A"), "b": score("B")})
        fixture_ref = {"bundle_id": bundle, "path": fixture.name, "sha256": digest(fixture)}
        def ref(key):
            return {**fixture_ref, "pointer": "/" + key}
        spec = {"family_id": "SYN-FAMILY", "materials": [{"material_id": name, "version": "1",
                "bundle_id": bundle, "path": name + ".txt", "sha256": digest(root / (name + ".txt"))}
                for name in ("A", "B")], "comparison": {"scope": "PAIR", "task_ref": ref("task"),
                "condition_ref": ref("condition"), "context": {"task_id": "T1", "condition_id": "K1", "axis_id": "V5-Q2"},
                "variant_refs": [{"family_id": "SYN-FAMILY", "material_id": name, "version": "1"} for name in ("A", "B")]},
                "judgment": {"decision_kind": "DIRECTIONAL", "preference": "B", "grade_a": 3, "grade_b": 3,
                "grade_binding": {key: {**score(name), "score_ref": ref(key)}
                                  for key, name in (("a", "A"), ("b", "B"))},
                "benefit": "直接比较形态", "soft_cost": "少一次全幅回看"}, "is_synthetic": True}
        def run(item):
            return execute({"operation": "evaluate_case", "input": item}, {bundle: root}, args.calibration)["result"]
        positive = run(spec)
        invalid = deepcopy(spec)
        invalid["materials"][1]["sha256"] = "0" * 64
        negative = run(invalid)
        return {"passed": positive["derived"]["numeric_same_grade"] is True
                and positive["judgment"]["preference"] == "B"
                and negative["derived"]["numeric_same_grade"] is None
                and negative["derived"]["grade_binding"]["source_validity"] == {"a": "VALID", "b": "INVALID"}
                and negative["judgment"]["grade_b"] == 3 and positive["judgment"]["soft_cost"] == "少一次全幅回看",
                "positive_input": spec, "positive_actual": positive, "negative_input": invalid, "negative_actual": negative}
    record("public_CASE_RECORD_material_and_score_binding", case_entry)
    example = subprocess.run([sys.executable, "-X", "utf8", "-B", "-m", "rc3", "examples/same_grade.json"],
                             cwd=rc3_root, capture_output=True, encoding="utf-8")
    result = json.loads(example.stdout)
    checks.append({"case": "public_same_grade_example", "passed": example.returncode == 0
                   and result["result"]["preference"] == "SYN-B" and result["result"]["grade_a"] == result["result"]["grade_b"] == 3,
                   "actual": result, "exit": example.returncode, "stderr": example.stderr})
    dump(args.output / "extra-controls.json", checks)
    summary = {"status": "PASS" if all(row["passed"] for row in [*cases, *checks]) else "FAIL",
               "budget_total": len(cases), "budget_passed": sum(row["passed"] for row in cases),
               "extra_controls_total": len(checks), "extra_controls_passed": sum(row["passed"] for row in checks),
               "failed_cases": [row["case"] for row in [*cases, *checks] if not row["passed"]]}
    dump(args.output / "summary.json", summary)
    print(json.dumps(summary))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

