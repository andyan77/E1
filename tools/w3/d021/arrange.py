"""Build independent D020 review ZIPs and the coordinator-only reversible projection."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from html import escape
from pathlib import Path
import re
import secrets
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED

from restore import read, save, require, sha, verify_file


ROUND_CASES = {"INITIAL": 24, "ORDER": 20, "PACK": 20, "RELATION": 20, "PRIORITY": 8}
CASE_COUNTS = {"BASE": 20, "BOUNDARY": 4, "ORDER": 20, "PACK": 20, "RELATION": 20, "PRIORITY": 8}
VERSIONS = {"base_revision": 14, "decision": "D020", "material_version": "1.0.0",
            "semantic_version": "0.2.0", "professional_rubric_version": "E1_RC2",
            "extension_spec_version": "E1_RC3_EXTENSION_1.0.1"}

MANUAL = "protocol/RC2_无答案评委手册.txt"
RUBRIC = "protocol/RC2_机器标尺.json"
RULES = "protocol/W3_reading_rules.txt"


def token(seed, *parts):
    return hashlib.sha256(("/".join((seed, *parts))).encode("utf8")).hexdigest()[:16].upper()


def index(rows, key):
    out = {row[key]: row for row in rows}
    require(len(rows) == len(out), f"Duplicate {key}")
    return out


def package_round(condition):
    return "INITIAL" if condition in ("BASE", "BOUNDARY") else condition


def pagehashes(material):
    return [page["sha256"] for page in material["page_images"]]


def profile(case):
    return [(row["material_id"], row["external_description"]) for row in case["materials"]]


def control_checks(pool, families, variants, material):
    grouped = defaultdict(dict)
    for current in variants.values():
        c, condition, fid = current["case_id"], current["condition"], current["family_id"]
        case = pool[c]
        require(c not in (x["case_id"] for x in grouped[fid].values()) and condition not in grouped[fid],
                f"Duplicate input condition {fid} {condition}")
        grouped[fid][condition] = case
        require(current["display_material_ids"] == [x[0] for x in profile(case)]
                and [x["display_label"] for x in case["materials"]] == ["1", "2"], c)
        f = families[fid]
        require(case["related_alternative_material_id"] == f["material_bindings"]["C"]["material_id"], c)
        require(all(material[m]["author_family_id"] == fid for m, _ in profile(case)), c)
        for decl in case["materials"]:
            mat = material[decl["material_id"]]
            require(decl["atlas_pages"] == mat["atlas_pages"] and decl["sha256"] == mat["sha256"]
                    and decl["material_version"] == mat["version"], "Source artwork binding " + c)
    out = []
    for fid, cases in sorted(grouped.items()):
        f = families[fid]
        expected_conditions = ({"BOUNDARY"} if f["classification"] == "BOUNDARY" else
                               {"BASE", "ORDER", "PACK", "RELATION"} | ({"PRIORITY"} if f["priority_test"] else set()))
        require(cases.keys() == expected_conditions, f"Control coverage {fid}")
        base = cases.get("BASE")
        if base is None:
            require(cases["BOUNDARY"]["task"] == f["task"], f"Boundary task {fid}")
            continue
        require(base["task"] == f["task"], f"Baseline task {fid}")
        originals = profile(base)
        for condition in sorted(expected_conditions - {"BASE"}):
            c = cases[condition]
            row = variants[c["case_id"]]
            pp = profile(c)
            task_fields_changed = sorted(k for k in base["task"] if base["task"][k] != c["task"][k])
            require(all(c[k] == base[k] for k in ("response_scope", "related_alternative_material_id", "fact_source_ids")),
                    f"Collateral change {fid} {condition}")
            protected = {"source_records_unchanged": True, "third_work_unchanged": True,
                         "task_fields_changed": task_fields_changed}
            if condition == "ORDER":
                require(pp == originals[::-1] and c["task"] == base["task"], f"Order {fid}")
            elif condition == "PACK":
                slot = row["packaging_target_display_index"] - 1
                changes = [i for i, pair in enumerate(zip(pp, originals)) if pair[0][1] != pair[1][1]]
                require(changes == [slot] and [m for m, _ in pp] == [m for m, _ in originals]
                        and c["task"] == base["task"], f"Packaging {fid}")
                protected["external_text_slot"] = slot + 1
            elif condition == "RELATION":
                relation = f["relation_test"]
                old = f["material_bindings"][relation["changed_edition"]]["material_id"]
                new = f["material_bindings"][relation["replacement_edition"]]["material_id"]
                expected = [(new if m == old else m, p) for m, p in originals]
                slot = next(i for i, (m, _) in enumerate(originals) if m == old)
                require(pp == expected and c["task"] == base["task"]
                        and pagehashes(material[old]) != pagehashes(material[new]),
                        f"Relation replacement {fid}")
                protected.update(replaced_slot=slot + 1, replaced_material_id=old, replacement_material_id=new,
                                 actual_declared_edit=relation["actual_change"], protected_editorial_conditions=relation["held_constant"],
                                 original_side_sha256=pagehashes(material[old]), variant_side_sha256=pagehashes(material[new]))
            elif condition == "PRIORITY":
                require(pp == originals and task_fields_changed == ["objective", "value_priorities"]
                        and c["task"] == f["priority_test"]["task_override"], f"Priority {fid}")
                protected["hard_constraints_byte_equivalent"] = c["task"]["hard_constraints"] == base["task"]["hard_constraints"]
            out.append({"family_id": fid, "condition": condition, "baseline_case_id": base["case_id"],
                        "case_id": c["case_id"], "result": "PASS", **protected})
    return out


CSS = """html{background:#f4f4f2;color:#202321}body{max-width:1440px;margin:36px auto;padding:0 24px;
font:16px/1.7 system-ui,sans-serif}a{color:#174b72}h1,h2,h3{line-height:1.25}section{margin:24px 0}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}.card{min-width:0;padding:18px;
background:white;border:1px solid #ddd}img{max-width:100%;height:auto}figure{margin:12px 0}
figcaption{font-size:.92em}li{margin:.25em 0}details{margin:16px 0;overflow-wrap:anywhere}
@media(max-width:800px){.pair{display:block}.card{margin:16px 0}}"""


def html_page(title, body):
    return ("<!doctype html><html lang='zh-CN'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{escape(title)}</title><style>{CSS}</style><body>{body}</body></html>")


def case_html(c):
    t = c["task"]
    def listing(values):
        return "<ul>" + "".join(f"<li>{escape(x)}</li>" for x in values) + "</ul>"
    def material(card):
        pages = "".join(f"<figure><a href='../{p['path']}'><img src='../{p['path']}' loading='lazy' "
                        f"alt='{card['material_id']} 第 {p['page']} 页'></a>"
                        f"<figcaption>{card['material_id']} · 第 {p['page']} 页 · 点击打开原尺寸</figcaption></figure>"
                        for p in card["pages"])
        caption = escape(card.get("external_description", ""))
        return (f"<article class='card'><h3>{card['display_label']} · {card['material_id']}</h3>"
                f"<p>{caption}</p>{pages}</article>")
    heading = (f"<p><a href='../index.html'>题目目录</a></p><h1>{c['case_id']}</h1><h2>任务</h2>"
               f"<p>{escape(t['objective'])}</p><p>受众 · {escape(t['audience'])}<br>"
               f"媒介 · {escape(t['medium'])}<br>观看条件 · {escape(t['viewing_conditions'])}</p>")
    constraints = listing([x["id"]+" · "+x["requirement"] for x in t["hard_constraints"]])
    priorities = listing([x["value"]+" · "+x["priority_basis"] for x in t["value_priorities"]])
    facts = "".join(f"<details><summary>{escape(s['title'])} · {s['fact_id']}</summary>{listing(s['facts'])}"
                    f"<p><a href='../{s['record_path']}'>随包原记录</a> · "
                    f"<a href='{escape(s['url'],quote=True)}'>机构来源</a></p></details>" for s in c["facts"])
    original_links = "".join(f"<p><a href='../{o['path']}'>{escape(o['original_id']+' · '+o['title'])}</a></p>"
                             for o in c["originals"])
    return html_page(c["case_id"], heading+f"<h3>必要条件</h3>{constraints}<h3>价值优先</h3>{priorities}"
                     f"<h2>必要真源</h2>{facts}<details><summary>原作数字图</summary>{original_links}</details>"
                     f"<h2>待比较作品</h2><p>{escape(c['response_scope'])}</p>"
                     f"<section class='pair'>{''.join(map(material,c['materials']))}</section>"
                     f"<h2>相关替代</h2>{material(c['alternative'])}")


def map_page(public, private, material_row):
    require(len(public["pages"]) == len(private["pages"]), "Page coverage mismatch")
    require([x["sha256"] for x in public["pages"]] == pagehashes(material_row), "Page bytes differ")
    require([p["source_atlas_page"] for p in private["pages"]] == material_row["atlas_pages"], "Atlas map differs")


def create_round(src, target, seed, window, round_name, rows, data):
    # New outward IDs for each window and round. Identical work bytes and in-case display order are preserved.
    alias = lambda *parts: token(seed, window, round_name, *parts)
    package = "R-"+alias("package")
    out = target/f"{package}.zip"
    docs, bodies, assets, answers, mapping = [], {}, {}, [], []
    rows.sort(key=lambda row: alias("order", row["case_id"]))
    for src_case in rows:
        scoped = alias("case", src_case["case_id"])
        case_id = "C-"+scoped
        v = data["variants"][src_case["case_id"]]
        f = data["families"][v["family_id"]]
        mat = data["material"]
        id_map, work_map = {}, []
        def artwork(mid, label, ext=None):
            original = mat[mid]
            opaque = "M-"+alias(scoped, "work", mid)
            id_map[mid] = opaque
            public = {"material_id": opaque, "display_label": label,
                      "material_version": original["version"], "evidence_stage": original["evidence_stage"], "pages": []}
            private = {"material_id": mid, "anonymous_material_id": opaque, "display_label": label,
                       "edition": original["author_edition_id"], "version": original["version"],
                       "element_positions": original["element_positions"], "pages": []}
            if ext is not None:
                public["external_description"] = ext
            for p in original["page_images"]:
                num = p["page_in_material"]
                dest = f"images/{opaque}-{num:02d}.png"
                assets[dest] = src / p["path"]
                public["pages"].append({"path": dest, "page": num, "sha256": p["sha256"], "size_pixels": p["size_pixels"]})
                private["pages"].append({"source_atlas_page": p["atlas_page"], "source_relpath": p["path"],
                    "output_relpath": dest, "output_page": num, "output_sha256": p["sha256"]})
            map_page(public, private, original)
            work_map.append(private)
            return public
        facts, originals, evidence_map = [], [], []
        for sid in src_case["fact_source_ids"]:
            record = data["facts"][sid]
            opaque = "S-"+alias(scoped, "source", sid)
            file = f"facts/{opaque}.json"
            raw = read(src / record["record_path"])
            renamed = isinstance(raw, dict) and raw.get("source_id") == sid
            if renamed:
                raw["source_id"] = opaque
                bodies[file] = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
                output_hash = hashlib.sha256(bodies[file].encode("utf-8")).hexdigest()
            else:
                assets[file] = src / record["record_path"]
                output_hash = record["record_sha256"]
            facts.append({"fact_id": opaque, **{k: record[k] for k in ("title", "url", "facts")},
                          "record_path": file, "record_sha256": output_hash})
            evidence_map.append({"type": "source", "source_id": sid, "anonymous_id": opaque,
                                 "original_path": record["record_path"], "output_path": file,
                                 "frozen_sha256": record["record_sha256"], "sha256": output_hash,
                                 "projection": "SOURCE_ID" if renamed else None})
        wanted = {o["public_original_id"] for o in f["originals"]}
        for oid in sorted(wanted):
            o = data["originals"][oid]
            require(o["source_id"] in src_case["fact_source_ids"], "Original has no task source")
            anon = "O-"+alias(scoped, "original", oid)
            file = f"originals/{anon}{Path(o['path']).suffix}"
            assets[file] = src / o["path"]
            originals.append({"original_id": anon, "path": file, **{k: o[k] for k in
                              ("title", "creator", "date", "credit", "rights", "dimensions", "sha256", "source_url", "representation")}})
            evidence_map.append({"type": "original", "source_id": oid, "anonymous_id": anon,
                                 "original_path": o["path"], "output_path": file, "sha256": o["sha256"]})
        public = {**{k: src_case[k] for k in ("task_id", "task", "material_version",
                   "semantic_version", "professional_rubric_version", "extension_spec_version", "evidence_stage",
                   "response_scope")}, "case_id": case_id,
                  "materials": [artwork(m["material_id"], m["display_label"], m["external_description"])
                                for m in src_case["materials"]],
                  "alternative": artwork(src_case["related_alternative_material_id"], "相关方案"),
                  "facts": facts, "originals": originals}
        docs.append(public)
        answer = deepcopy(data["answers"][src_case["case_id"]])
        answer["case_id"] = case_id
        answer["material_versions"] = {id_map[k]: ver for k, ver in answer["material_versions"].items()}
        for item in answer["single_work_judgments"]:
            item["material_id"] = id_map[item["material_id"]]
        answer["condition_branches"] = {}
        answers.append(answer)
        mapping.append({"case_id": case_id, "source_case_id": src_case["case_id"], "family_id": v["family_id"],
                        "condition": v["condition"], "scope": "PAIR", "works": work_map, "evidence": evidence_map})
        bodies[f"cases/{case_id}.html"] = case_html(public)
    js = lambda x: json.dumps(x, ensure_ascii=False, indent=2) + "\n"
    answer_file = {**data["empty_sheet"], "answers": answers}
    index_body = ("<h1>评审材料</h1><p>先看任务、真源和完整作品，再填写答卷。点击作品页可打开原尺寸。"
                  "证据写明匿名材料编号、页和具体区域。</p><ul>"
                  "<li><a href='answers_template.json'>空答卷</a></li><li><a href='receipt_template.json'>评审回执</a></li>"
                  "<li><a href='case_records.json'>本包题目数据</a></li>"
                  "<li><a href='protocol/reading.txt'>阅读规则</a></li>"
                  "<li><a href='protocol/rubric.txt'>专业标尺</a></li></ul><h2>题目</h2><ol>"
                  + "".join(f"<li><a href='cases/{c['case_id']}.html'>{c['case_id']}</a></li>" for c in docs) + "</ol>")
    bodies.update({"index.html": html_page("评审材料", index_body), "case_records.json": js({"cases":docs}),
                   "answers_template.json": js(answer_file), "receipt_template.json": js(data["empty_receipt"])})
    rules = (src/RULES).read_text(encoding="utf-8").replace("例如W3-M001#第1页右侧图注", "例如按本题材料编号标记第1页右侧图注")
    rules += ("\n推荐填写 DIRECTIONAL、EQUAL、CONDITIONAL 或 INSUFFICIENT_MATERIAL。"
              "有单一推荐时填本题匿名材料编号。条件选择可在 condition_branches 填写条件及对应匿名编号。\n"
              "答卷与回执保留实际主体、新上下文编号、本包摘要及完成题目。证据坐标使用 material_id、page、region，"
              "也可用“材料编号#第1页具体区域”表示。说明本次未取得的证据和可判范围。\n")
    bodies["protocol/reading.txt"] = rules
    assets.update({"protocol/rubric.txt": src/MANUAL, "protocol/rubric.json": src/RUBRIC})
    expected = set(bodies) | set(assets)
    with ZipFile(out, "x", compression=ZIP_DEFLATED, compresslevel=3) as z:
        for key, value in sorted(bodies.items()):
            z.writestr(key, value.encode("utf-8"))
        for name, path in sorted(assets.items()):
            z.write(path, name, compress_type=ZIP_STORED if path.suffix.lower() in (".png", ".jpg") else ZIP_DEFLATED)
    return {"window":window,"round":round_name,"package_id":package,"file":out.name,"bytes":out.stat().st_size,
            "sha256":sha(out),"case_count":len(docs),"cases":mapping,"archive_entries":sorted(expected)}


def arrange(root, output, coordinator):
    output.mkdir(parents=True, exist_ok=True)
    coordinator.mkdir(parents=True, exist_ok=True)
    src = root / "reviewer_payload"
    sealed = root / "coordinator"
    all_maps = read(sealed/"material_map.json")
    pool = index(read(src/"cases_index.json")["cases"],"case_id")
    atlas = index(all_maps["materials"], "material_id")
    variants = index(read(sealed/"variant_map.json")["cases"],"case_id")
    families = index(read(sealed/"reference_judgments.json")["records"],"family_id")
    require(len(pool)==92 and pool.keys()==variants.keys() and len(families)==24, "Frozen coverage")
    require(Counter(x["condition"] for x in variants.values()) == CASE_COUNTS, "Input conditions")
    for row in pool.values():
        require(row == read(src/f"cases/{row['case_id']}.json"), row["case_id"])
    ans = read(src/"answers_template.json")
    cards = index(ans.pop("answers"),"case_id")
    info = {"families": families, "material": atlas, "variants":variants, "answers":cards,
            "facts":index(all_maps["sources"],"source_id"),"originals":index(all_maps["originals"],"original_id"),
            "empty_sheet":ans, "empty_receipt":read(src/"receipt_template.json")}
    checked = control_checks(pool, families, variants, atlas)
    save(coordinator/"control_source.json", checked)
    gates = read(sealed/"acceptance_basis.json")["reviewer_gates"]
    seed = secrets.token_hex(32)
    rounds = []
    for reviewer in ("05","06"):
        for name, expected in ROUND_CASES.items():
            selected = [x for cid,x in pool.items() if package_round(variants[cid]["condition"])==name]
            require(len(selected)==expected,"Round size changed")
            item = create_round(src, output, seed, reviewer, name, selected, info)
            rounds.append(item)
            print(f"{reviewer} {name} {item['case_count']} {item['file']} {item['bytes']}", flush=True)
    save(coordinator/"anonymous_mapping.json", {"versions": VERSIONS, "seed":seed, "rounds":rounds})
    config = {"versions":VERSIONS, "reference":{"seal_sha256":sha(sealed/"REFERENCE_SEAL.json"),
                  "judgments_sha256":sha(sealed/"reference_judgments.json"),"source_type":"MODEL"},
                  "gates":gates,"round_counts":ROUND_CASES,
                  "families":{fid:{"classification":f["classification"], "test_conditions":
                       {v["condition"]:{"source_case_id":v["case_id"],"reference_material_id":v["reference_preference"],
                        "reference_pointer":v["reference_location"]} for v in variants.values() if v["family_id"]==fid}}
                      for fid,f in families.items()}}
    save(coordinator/"recalculation_config.json",config)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("review_zips",type=Path)
    p.add_argument("coordinator",type=Path)
    a=p.parse_args()
    arrange(a.root,a.review_zips,a.coordinator)

