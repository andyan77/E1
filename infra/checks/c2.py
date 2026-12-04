"""Public synthetic CLI controls bound to accepted C2 clauses.

These controls check engineering behavior. Original 24/35 vectors and RC2.7
replay remain separate gates; synthetic records do not establish review quality.
"""
from copy import deepcopy
import json
import sys


C2 = "deliveries/C2/C2_CODEX_ENGINEER_001"


def verify(context):
    # The fixture comes from the verifier checkout, not candidate examples.
    original = json.loads((context.trusted_root / C2 / "examples/same_grade.json").read_bytes())
    cwd = context.candidate_root / C2

    def run(test_id, clauses, request, expected_exit, check, extra=()):
        context.run_case(test_id, clauses, request,
                         lambda path: [sys.executable, "-X", "utf8", "-B", "-m", "rc3", path, *extra],
                         cwd, expected_exit, check)

    def rejected(value):
        return value.get("status") == "REJECTED" and isinstance(value.get("error"), str) and bool(value["error"])

    def same_grade(value):
        result = value["result"]
        return (value["operation"] == "professional_record" and value["semantic_version"] == "0.2.0"
                and value["extension_spec_version"] == "E1_RC3_EXTENSION_1.0.1"
                and result["preference"] == "SYN-B" and result["grade_a"] == result["grade_b"] == 3
                and type(result["grade_a"]) is type(result["grade_b"]) is int
                and result["is_synthetic"] is True)

    run("C2.S03.same_grade_preference", ["S03", "professional_record"], original, 0, same_grade)

    out_of_scope = deepcopy(original)
    out_of_scope["input"]["preference"] = "SYN-OUTSIDE"
    run("C2.CLI.reject_out_of_scope", ["professional_record", "CLI"], out_of_scope, 2, rejected)

    boolean_grade = deepcopy(original)
    boolean_grade["input"]["grade_a"] = True
    run("C2.S03.reject_boolean_grade", ["S03", "CLI"], boolean_grade, 2, rejected)

    # Public synthetic source verifies the legacy alias without inventing an
    # actual reviewer or reading private original answers.
    fixture = context.fixture("actor.json", {"runtime_model": "SYN-MODEL", "is_synthetic": True})
    fixture_record = context.inputs[-1]
    ref = {"bundle_id": "SYN", "path": fixture.name, "sha256": fixture_record["sha256"],
           "pointer": "/runtime_model"}
    alias = deepcopy(original)
    alias["input"]["provenance"] = {"reviewer_type": "MODEL", "actor_model_ref": ref, "is_synthetic": True}

    def alias_compatible(value):
        provenance = value["result"]["provenance"]
        return (same_grade(value) and provenance["actual_actor_ref"] == ref
                and provenance["actor_model_ref"] == ref and provenance["actual_actor"] == "SYN-MODEL"
                and provenance["reviewer_type"] == "MODEL" and provenance["is_synthetic"] is True)

    extra = ["--bundle", "SYN=" + str(fixture.parent)]
    run("C2.ENGR_N01.model_alias", ["ENGR-N01", "S11"], alias, 0, alias_compatible, extra)
    human_alias = deepcopy(alias)
    human_alias["input"]["provenance"]["reviewer_type"] = "HUMAN"
    run("C2.ENGR_N01.reject_human_alias", ["ENGR-N01", "S11", "CLI"], human_alias, 2, rejected, extra)

    run("C2.CLI.reject_unknown_operation", ["CLI"],
        {"operation": "SYN_UNKNOWN_OPERATION", "input": {}}, 2, rejected)
