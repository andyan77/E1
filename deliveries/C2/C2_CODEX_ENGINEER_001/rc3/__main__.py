"""Read an RC3 operation from JSON and print its structured result."""
import argparse
import json
from pathlib import Path
import sys

from . import engine as e
from .migrate import adapt_candidate, adapt_pair, adapt_review_layer
from .sources import ContractError, Sources, read_json, require


def execute(request, bundle_roots, calibration):
    operation, data = request["operation"], request["input"]
    sources = Sources(bundle_roots)
    fixture_ref = request.get("fixture_ref")
    if fixture_ref:
        sources.fixture = sources.get(fixture_ref)

    def legacy():
        require(calibration is not None, "This operation needs the RC2.7 calibration root")
        return e.legacy_engine(calibration)

    operations = {
        "professional_record": lambda: e.professional_record(data, sources),
        "evaluate_case": lambda: e.evaluate_case(data, sources, legacy()._gain),
        "condition_view": lambda: e.condition_view(data.get("judgment"), data["condition_id"],
                                                   data.get("condition_grades"), sources),
        "stable_display": lambda: e.stable_display(data["rounds"]),
        "material_binding": lambda: e.bind_materials(sources.get(data["registry_ref"]), data["claims"],
                                                      data["dependencies"], sources),
        "check_score": lambda: e.check_score(data, sources, legacy()._gain),
        "compare_scores": lambda: e.compare_scores(data["a"], data["b"], data["context"], sources, legacy()._gain),
        "eligibility": lambda: e.eligibility(sources.get(data["constraint_registry_ref"]), data["checks"],
                                              sources, explicit_zero=data.get("zero_conditions_explicit") is True),
        "pair_set": lambda: e.pair_set(data["pairs"], data["scope"], data["context"],
                                       e.professional_record(data["candidate_judgment"], sources)
                                       if data.get("candidate_judgment") else None),
        "disagreement": lambda: e.review_disagreement(data, sources),
        "count_families": lambda: e.count_families(data),
        "knowledge_use": lambda: e.knowledge_use(data, sources, e.inherited_integration(
            sources.get(data["legacy_input_ref"]), legacy()).get("result") if data.get("legacy_input_ref") else None),
        "material_availability": lambda: e.material_availability(data),
        "diagnostic": lambda: e.diagnostic(sources.get(data["plan_ref"]), data.get("result"), sources),
        "inherited_integration": lambda: e.inherited_integration(data, legacy()),
        "with_legacy_result": lambda: e.with_legacy_result(e.professional_record(data["professional"], sources),
            e.inherited_integration(data["rc27_input"], legacy())),
        "adapt_w1_pair": lambda: adapt_pair(sources.get(data["record_ref"]), sources),
        "adapt_w1_candidate": lambda: adapt_candidate(sources.get(data["record_ref"]), sources),
        "adapt_b_review": lambda: adapt_review_layer(sources.get(data["record_ref"]), sources),
    }
    require(operation in operations, f"Unknown operation: {operation}")
    return {"operation": operation, "semantic_version": e.SEMANTIC_VERSION,
            "extension_spec_version": e.VERSION, "result": operations[operation]()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--bundle", action="append", default=[], metavar="BUNDLE_ID=PATH")
    parser.add_argument("--calibration", type=Path)
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        roots = dict(x.split("=", 1) for x in args.bundle)
        result = execute(read_json(args.request), roots, args.calibration)
    except (ContractError, OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(json.dumps({"status": "REJECTED", "error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    payload = result["result"]
    if result["operation"] == "with_legacy_result":
        payload = payload["inherited_rc27"]
    return 2 if payload.get("pipeline_admission") is False or payload.get("input_status") == "INVALID_BUDGET_INPUT" else 0


if __name__ == "__main__":
    raise SystemExit(main())

