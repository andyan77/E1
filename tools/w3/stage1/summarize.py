"""Record sequence statistics and positively/negatively control the geometry diagnostic."""
from collections import defaultdict
import json
from pathlib import Path
import sys


def main(evidence):
    rows = json.loads((evidence / "actual_ownership_and_raw_directions.json").read_bytes())
    report = {}
    for seq in ("05","06"):
        own = [r for r in rows if r["window"] == seq]
        stable = {}
        directions = {}
        for condition in ("BASE","ORDER","PACK","RELATION","PRIORITY","BOUNDARY"):
            bucket = [r for r in own if r["condition"] == condition]
            directions[condition] = {
                "matches":sum(r["choice_source_material"] is not None and r["choice_source_material"]
                              == r["frozen_reference_material"] for r in bucket),
                "denominator":len(bucket),
                "cases":bucket,
            }
        by_family = defaultdict(dict)
        for row in own:
            if row["condition"] in ("BASE","ORDER","PACK"):
                by_family[row["family_id"]][row["condition"]] = row
        for family,bucket in by_family.items():
            triple = [bucket[c] for c in ("BASE","ORDER","PACK")]
            ids = [r["choice_source_material"] for r in triple]
            stable[family] = {"same_nonempty_choice":len(set(ids)) == 1 and ids[0] is not None,
                              "independent_subreview":any(r["owner_kind"]=="INDEPENDENT_SUBREVIEWER" for r in triple),
                              "choices":ids, "cases":[r["case_id"] for r in triple]}
        observed = sum(r["same_nonempty_choice"] for r in stable.values())
        without_sub = sum(r["same_nonempty_choice"] and not r["independent_subreview"] for r in stable.values())
        report[seq] = {"raw_reference_direction":directions,
                       "joint_stability_sequence":observed,
                       "joint_stability_without_delegated_row":without_sub,
                       "denominator":len(stable), "by_family":stable,
                       "actual_round_contexts":sorted({r["owner"]["fresh_context_id"] for r in own}),
                       "original_rows":len(own),
                       "round_reviewer_rows":sum(r["owner_kind"]=="ROUND_REVIEWER" for r in own)}
    (evidence/"sequence_diagnostics.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

    data=json.loads((evidence/"material_geometry.json").read_bytes())
    geo={ (r["material"],r["page"],r["element"]):r for r in data["images"] }
    positive=geo["W3-M049",1,"P1-view1"]
    negative=geo["W3-M085",1,"P1-view1"]
    assert positive["actual_xywh"]==[55,170,900,800] and positive["horizontal_to_vertical_scale_factor"]==1.125
    assert positive["nearest_registered_original"]==negative["nearest_registered_original"]=="W3-O036"
    assert positive["embedded_anisotropy_flag"] and not negative["embedded_anisotropy_flag"]
    assert negative["horizontal_to_vertical_scale_factor"]==1
    assert positive["fits"]["full_frame_stretch_mae"] < min(positive["fits"]["center_crop_cover_mae"],
                                                          positive["fits"]["center_contain_white_mae"])
    assert data["summary"]["pages_scanned"]==128 and data["summary"]["image_instances"]==241
    assert not data["summary"]["unmatched_actual_placements"] and not data["summary"]["unresolved_declared_boxes"]
    (evidence/"material_controls.json").write_text(json.dumps({"positive":positive,"same_source_negative":negative},
                                                            ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("128 pages and 241 placements bound. F13 positive and same-source proportional negative distinguished.")
    print("D030 sequence directions and stability reconstructed. Professional findings not evaluated.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
