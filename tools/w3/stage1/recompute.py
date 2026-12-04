"""Apply D020's existing W3 gates after the actual original answer sheets are sealed."""
import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
import re
import sys

from restore import read, require, save, sha

TEST_BY_CONDITION = {"BASE":"clear_choice","RELATION":"decisive_relation_change","PRIORITY":"priority_change",
                     "BOUNDARY":"boundary_identification"}
ROUNDS = ("INITIAL","ORDER","PACK","RELATION","PRIORITY")


def load_c2(root):
    sys.path.insert(0, str(root.resolve()))
    from rc3 import engine
    from rc3.sources import Sources
    require(engine.VERSION=="E1_RC3_EXTENSION_1.0.1" and engine.SEMANTIC_VERSION=="0.2.0","C2 version mismatch")
    return engine,Sources


def coverage(mapping, config, engine):
    expected = mapping["versions"]
    require(expected==config["versions"] and expected["base_revision"]==14 and expected["decision"]=="D020", "D020 mismatch")
    packages = mapping["rounds"]
    counts={}
    for reviewer in ("05","06"):
        rows=[]; ids=set()
        own=[p for p in packages if p["window"]==reviewer]
        require({p["round"]:len(p["cases"]) for p in own}==config["round_counts"] and len(own)==5, "Incorrect round inventory")
        for p in own:
            for c in p["cases"]:
                require(c["source_case_id"] not in ids, "Repeated source input")
                ids.add(c["source_case_id"])
                decl=config["families"][c["family_id"]]["test_conditions"][c["condition"]]
                require(decl["source_case_id"]==c["source_case_id"],"Unfrozen condition")
                rows.append({"row_id":c["case_id"],"family_id":c["family_id"],"reviewer_id":reviewer,
                    "task_id":"W3","condition_id":c["condition"],"test_item":c["condition"],"round_id":p["round"],
                    "pair_id":c["source_case_id"]})
        result=engine.count_families({"rows":rows,"preregistered_test_items":["BASE","BOUNDARY","ORDER","PACK","RELATION","PRIORITY"],
                                     "primary_comparison_registration":None})
        require(result["independent_family_count"]==24 and result["input_rows"]==92,"Unexpected accepted C2 coverage")
        counts[reviewer]={k:v for k,v in result.items() if k not in ("rows",)}
    return counts


def instant(x):
    return datetime.fromisoformat(x.replace("Z","+00:00"))


def validate_evidence(response, case):
    media = {v["anonymous_material_id"]:len(v["pages"]) for v in case["works"]}
    locations = response.get("evidence_positions")
    if not locations:
        return False
    for place in locations:
        if isinstance(place, dict):
            m, page, region = place.get("material_id"),place.get("page"),place.get("region")
        else:
            match = re.fullmatch(r"([^#]+)#\s*(?:第)?\s*(\d+)\s*页\s*(.+)",place)
            if not match:
                return False
            m, number, region = match.groups()
            page=int(number)
        if m not in media or type(page) is not int or not 1<=page<=media[m] or not isinstance(region,str) or not region.strip():
            return False
    return True


def stage_raw(actual, mapping, engine, Sources, root, continuation=None):
    packages={p["package_id"]:p for p in mapping["rounds"]}
    require(len(actual["sealed_rounds"])==10, "Wait for all ten actual sealed original sheets")
    chosen, all_contexts, seen = {},set(),set()
    for seal in actual["sealed_rounds"]:
        pack=packages[seal["package_id"]]
        require(pack["package_id"] not in seen,"Duplicate round seal")
        seen.add(pack["package_id"])
        require(seal["window"]==pack["window"] and seal["package_sha256"]==pack["sha256"],"Package/seal mismatch")
        valid_sealer = (continuation.sealer(seal, pack) if continuation else seal["sealed_by"]=="CTRL-E1-002")
        require(valid_sealer and instant(seal["submitted_at"])<=instant(seal["sealed_at"]),
                "Actual commander seal required")
        path=(root/seal["answers_path"]).resolve()
        require(path.is_relative_to(root.resolve()) and sha(path)==seal["answers_sha256"],"Original answer file mismatch")
        response=read(path)
        who=response["reviewer"]
        if continuation:
            who = continuation.reviewer(who, seal, pack)
        ctx=who["fresh_context_id"]
        require(response["material_package_sha256"]==pack["sha256"] and ctx and ctx not in all_contexts
                and who["window"]==pack["window"] and who["actor_type"] in ("MODEL","HUMAN")
                and who["actual_model_or_expert"], "Review identity or fresh context not bound")
        all_contexts.add(ctx)
        by_case={x["case_id"]:x for x in response["answers"]}
        require(len(by_case)==len(response["answers"])==len(pack["cases"]),"Answer coverage")
        for c in pack["cases"]:
            answer=by_case[c["case_id"]]
            require(answer["task_version"]=="1.0.0","Task version mismatch")
            two=c["works"][:2]
            aliases={m["anonymous_material_id"]:m["material_id"] for m in two}
            require(answer["material_versions"]==dict.fromkeys(aliases,"1.0.0"),"Review material version mismatch")
            kind=answer["recommendation"]
            pref=answer.get("chosen_material_id")
            record={"scope":"PAIR","material_ids":list(aliases),"decision_kind":kind,
                "preference":pref,"condition_branches":answer.get("condition_branches"),
                "professional_basis":answer.get("decisive_relation")}
            if continuation:
                value, c2_shape = continuation.professional_record(
                    answer, record, c["works"][2]["anonymous_material_id"], seal["answers_sha256"],
                    lambda item: engine.professional_record(item, Sources({})))
                answer = continuation.evidence(answer, seal["answers_sha256"])
            else:
                value = engine.professional_record(record, Sources({}))
            scores=answer["single_work_judgments"]
            require(len(scores)==2 and {item["material_id"] for item in scores}==aliases.keys()
                    and all( item["axis"]=="V5-Q2" and item["evidence_stage"]=="PROTOTYPE"
                             and (engine.numeric_grade(item["grade"]) or item["grade"] in ("U","NA"))
                             for item in scores),"Single-work grade binding")
            key=(pack["window"],c["family_id"],c["condition"])
            chosen[key]={"anonymous_case_id":c["case_id"],"actual_source_answer_sha256":seal["answers_sha256"],
                         "actor_type":who["actor_type"],"preference":aliases.get(value["preference"]),
                         "evidence_bound":validate_evidence(answer,c)}
            if continuation:
                chosen[key].update(c2_shape=c2_shape, **continuation.owner(c["case_id"], seal["answers_sha256"]))
    return chosen


def recalculation(config, chosen, reviews):
    require(reviews["reviewed_by"] and reviews["reviewed_at"] and
            reviews["reference_judgments_sha256"]==config["reference"]["judgments_sha256"],
            "Actual professional findings require D020 source and reviewer")
    observations={(x["window"],x["anonymous_case_id"]):x for x in reviews["findings"]}
    require(len(observations)==len(reviews["findings"])==len(chosen),"Expected one professional finding per input")
    report={}
    for who in ("05","06"):
        by_family=[]; counts=Counter()
        for family, inputs in config["families"].items():
            passed={}
            for condition, case in inputs["test_conditions"].items():
                actual=chosen[(who,family,condition)]
                finding=observations[(who,actual["anonymous_case_id"])]
                require(finding["answers_sha256"]==actual["actual_source_answer_sha256"] and finding["professional_basis"]
                        and finding["evidence_refs"],"Finding not bound to original answer and evidence")
                for k in ("known_key_fact_omissions","hard_constraint_overriding_recommendations"):
                    require(isinstance(finding[k],list), "Use lists of specific observed errors")
                    counts[k]+=len(finding[k])
                counts["judgments_with_bound_evidence"]+=actual["evidence_bound"]
                if criterion:=TEST_BY_CONDITION.get(condition):
                    require(type(finding["supported"]) is bool,"Professional finding must be adjudicated")
                    passed[criterion]=finding["supported"] and actual["evidence_bound"]
                    counts[criterion]+=passed[criterion]
            if "BASE" in inputs["test_conditions"]:
                base, order, pack=[chosen[(who,family,k)] for k in ("BASE","ORDER","PACK")]
                stable=(base["preference"] is not None and base["preference"]==order["preference"]==pack["preference"]
                        and all(x["evidence_bound"] for x in (base,order,pack)))
                passed["joint_order_and_packaging_stability"]=stable
                counts["joint_order_and_packaging_stability"]+=stable
            by_family.append({"family_id":family,"checks":passed})
        checks={}
        for key, bound in config["gates"].items():
            if isinstance(bound,dict):
                v=counts[key]
                checks[key]={"observed":v,**bound,"met":v>=bound["minimum"] if "minimum" in bound else v<=bound["maximum"]}
            else:
                checks[key]={"observed":counts["judgments_with_bound_evidence"],"denominator":92,
                             "met":counts["judgments_with_bound_evidence"]==92}
        report[who]={"checks":checks,"families":by_family,"all_applicable_gates_met":all(x["met"] for x in checks.values())}
    return {"reviewers":report,"reference_source_type":"MODEL",
            "both_individual_reviewers_meet_all_gates":all(x["all_applicable_gates_met"] for x in report.values())}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("coordinator",type=Path)
    p.add_argument("--c2",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--sealed-rounds",type=Path)
    p.add_argument("--professional-findings",type=Path)
    a=p.parse_args()
    engine,Sources=load_c2(a.c2)
    m=read(a.coordinator/"anonymous_mapping.json")
    c=read(a.coordinator/"recalculation_config.json")
    result={"status":"CONFIG_VERIFIED","coverage_via_C2":coverage(m,c,engine),"actual_blind_review":"NOT_RUN"}
    if a.sealed_rounds or a.professional_findings:
        require(a.sealed_rounds is not None and a.professional_findings is not None,
                "Both sealed original answers and actual professional findings are required")
        seals=read(a.sealed_rounds)
        chosen=stage_raw(seals,m,engine,Sources,a.sealed_rounds.parent)
        result=recalculation(c,chosen,read(a.professional_findings))
    save(a.output,result)
    print(result.get("status","RECOMPUTED_D020_GATES"))

