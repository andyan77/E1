"""Verify W3 from reopened reviewer ZIPs against separate D020 sources."""
import argparse
from collections import Counter, defaultdict
import hashlib
from html.parser import HTMLParser
from io import BytesIO
import json
import posixpath
from pathlib import Path
import re
from zipfile import ZipFile

from PIL import Image, ImageChops
import fitz

from arrange import CASE_COUNTS, ROUND_CASES, index, package_round, profile
from restore import checked_members, read, require, save, sha


HEX = r"[0-9A-F]{16}"
PUBLIC_ID = re.compile(rf"\b[CMOS]-{HEX}\b")
SEALED = re.compile(
    r"\bW3-(?:V5-F\d{2}|[CMOS]\d{3})\b|W3_(?:COORDINATOR_SEALED|REVIEW_MATERIAL_POOL|Material_Atlas)"
    r"|reference_judgments|REFERENCE_SEAL|variant_map|material_map|author_edition_id|reference_preference"
    r"|related_alternative_material_id|packaging_target_display_index|expert_reading|treatment_group"
    r"|drive\.google\.com/file/d/1lehNbqZiQlqvy7Olh73DUlgcZGoxTDc6", re.IGNORECASE)
APPEARANCE_LABEL = re.compile(r"(?:BASE|ORDER|PACK|RELATION|PRIORITY|BOUNDARY)\b")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def visible_text(text, allowed):
    require(not SEALED.search(text), "Coordination marker in reviewer content")
    require(set(PUBLIC_ID.findall(text)) <= allowed, "Other-package anonymous identifier")


def archive_names(actual, expected):
    require(set(actual) == set(expected), f"Reviewer member list mismatch, extra={sorted(set(actual)-set(expected))}")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("src", "href"):
                self.links.append(value)


def verify_links(name, text, names):
    p = Links()
    p.feed(text)
    for link in p.links:
        if link.startswith("https://"):
            continue
        dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
        require(dest in names, f"Missing offline link: {name} -> {link}")
    return len(p.links)


def pixels(source, private, evidence):
    pool = source/"reviewer_payload"
    coords = source/"coordinator"
    m = read(coords/"material_map.json")
    a = index(m["materials"],"material_id")
    atlas_path = pool/"materials/W3_Material_Atlas.pdf"
    with fitz.open(atlas_path) as atlas:
        atlas_count = len(atlas)
    png_rows = []
    allowed_info = {"dpi","icc_profile","srgb","gamma","transparency","aspect"}
    for k, row in a.items():
        for p in row["page_images"]:
            atlas_page = p["atlas_page"]
            path = pool/p["path"]
            require(sha(path)==p["sha256"], "Source PNG mismatch")
            with Image.open(path) as loaded:
                require(set(loaded.info) <= allowed_info, f"PNG metadata outside visual calibration fields: {path.name}")
                im = loaded.convert("RGB")
            require(list(im.size)==p["size_pixels"], path.name)
            # Warm shared image caches can reuse another page's downsample.
            fitz.TOOLS.store_shrink(100)
            with fitz.open(atlas_path) as atlas:
                page = atlas[atlas_page-1]
                pix = page.get_pixmap(matrix=fitz.Matrix(im.width/page.rect.width, im.height/page.rect.height), alpha=False)
            overlay = Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
            require(overlay.size==im.size, f"Atlas page extent {atlas_page}")
            body_equal = ImageChops.difference(im.crop((0,0,1600,1060)),overlay.crop((0,0,1600,1060))).getbbox() is None
            require(body_equal, f"Atlas page body changed {atlas_page}")
            png_rows.append({"material_id":k,"page":p["page_in_material"],"atlas_page":atlas_page,"pixels":list(im.size),
                             "png_sha256":p["sha256"],"atlas_body_pixel_match":body_equal})
    require(atlas_count==128==len(png_rows) and {row["atlas_page"] for row in png_rows}==set(range(1,129)), "Atlas coverage")
    families = index(read(coords/"reference_judgments.json")["records"],"family_id")
    for f in families.values():
        for row in f["editions"]:
            for page in row["pages"]:
                for element in page["elements"]:
                    if "text" in element:
                        visible_text(element["text"],set())
    pairs = []
    for row in read(private/"control_source.json"):
        if row["condition"]!="RELATION":
            continue
        before, after = [a[row[k]] for k in ("replaced_material_id","replacement_material_id")]
        changes = []
        for old, new in zip(before["page_images"],after["page_images"]):
            with Image.open(pool/old["path"]) as a_im, Image.open(pool/new["path"]) as b_im:
                rect = ImageChops.difference(a_im.convert("RGB"),b_im.convert("RGB")).getbbox()
            changes.append({"base_page":old["atlas_page"],"edited_page":new["atlas_page"],"changed_pixel_bounds":rect})
        require(len(before["page_images"])!=len(after["page_images"]) or any(r["changed_pixel_bounds"] for r in changes),
                "Declared relation variant has no visual change")
        pairs.append({**row,"original_pages":len(before["page_images"]),"edited_pages":len(after["page_images"]),
                      "corresponding_pages":changes})
    save(evidence/"artwork_pixels.json", {"atlas_sha256":sha(pool/"materials/W3_Material_Atlas.pdf"),
         "renderer":f"PyMuPDF {fitz.VersionBind}", "body_rows_compared":[0,1060], "render_scope":"FRESH_DOCUMENT_PER_PAGE_WITH_STORE_CLEAR", "page_results":png_rows,
         "actual_replacement_results":pairs})
    return len(png_rows),len(pairs)


def audit(source, packages, private, output):
    output.mkdir(exist_ok=False,parents=True)
    maps = read(private/"anonymous_mapping.json")["rounds"]
    variants = index(read(source/"coordinator/variant_map.json")["cases"],"case_id")
    originals = index(read(source/"reviewer_payload/cases_index.json")["cases"],"case_id")
    frozen_answers = index(read(source/"reviewer_payload/answers_template.json")["answers"],"case_id")
    global_ids = set()
    suites = defaultdict(list)
    findings, observable = [], {}
    for pack in maps:
        p = packages/pack["file"]
        require(sha(p)==pack["sha256"] and p.stat().st_size==pack["bytes"], p.name)
        name_set = set(pack["archive_entries"])
        allowed_ids = {c["case_id"] for c in pack["cases"]}
        allowed_ids.update(w["anonymous_material_id"] for c in pack["cases"] for w in c["works"])
        allowed_ids.update(w["anonymous_id"] for c in pack["cases"] for w in c["evidence"])
        require(not allowed_ids & global_ids,"Reviewer or round aliases overlap")
        global_ids.update(allowed_ids)
        files_to_hash = {}
        with ZipFile(p) as z:
            checked_members(z)
            archive_names(z.namelist(), name_set)
            docs = index(json.loads(z.read("case_records.json"))["cases"],"case_id")
            templ = json.loads(z.read("answers_template.json"))
            answers = index(templ["answers"],"case_id")
            require(templ["template_status"]=="EMPTY_TEMPLATE_NOT_A_REVIEW"
                    and all(x is None for x in templ["reviewer"].values()) and templ["material_package_sha256"] is None,
                    "Review envelope is not empty")
            require(docs.keys()==answers.keys()=={c["case_id"] for c in pack["cases"]}, "Case/template drift")
            for internal in pack["cases"]:
                c = docs[internal["case_id"]]
                source_id = internal["source_case_id"]
                source_input = originals[source_id]
                require(package_round(variants[source_id]["condition"])==pack["round"],"Other round case")
                require(c["task"]==source_input["task"] and c["response_scope"]==source_input["response_scope"], "Task drift")
                require([w["material_id"] for w in internal["works"][:2]]==[x[0] for x in profile(source_input)]
                        and internal["works"][2]["material_id"]==source_input["related_alternative_material_id"],
                        "Displayed candidate order or third option changed")
                aprivate = [w["anonymous_material_id"] for w in internal["works"][:2]]
                require(answers[c["case_id"]]["material_versions"] == dict.fromkeys(aprivate, "1.0.0")
                        and [w["material_id"] for w in answers[c["case_id"]]["single_work_judgments"]]==aprivate, "Template mapping")
                filled = answers[c["case_id"]]
                empty = frozen_answers[source_id]
                require(all(filled[f]==empty[f] for f in empty.keys()-{"case_id","material_versions","single_work_judgments"})
                        and [{k:v for k,v in x.items() if k!="material_id"} for x in filled["single_work_judgments"]]==
                            [{k:v for k,v in x.items() if k!="material_id"} for x in empty["single_work_judgments"]]
                        and not filled["condition_branches"],"Template prefilled")
                body = z.read(f"cases/{c['case_id']}.html").decode("utf8")
                public = [*c["materials"],c["alternative"]]
                for material, w in zip(public,internal["works"]):
                    require(w["anonymous_material_id"]==material["material_id"] and
                            all(mat["path"] in body for mat in material["pages"]), "Artwork view binding")
                    for atom, proof in zip(material["pages"],w["pages"]):
                        require(atom["path"]==proof["output_relpath"]
                                and atom["sha256"]==proof["output_sha256"] and atom["page"]==proof["output_page"], "Output page map")
                        files_to_hash[atom["path"]]=atom["sha256"]
                require([w.get("external_description") for w in c["materials"]]==[x[1] for x in profile(source_input)],
                        "Visible description differs from intended control")
                for ev in internal["evidence"]:
                    require(ev["output_path"] in body, "Visible source link absent")
                    files_to_hash[ev["output_path"]]=ev["sha256"]
                    if ev.get("projection") == "SOURCE_ID":
                        frozen_record = read(source/"reviewer_payload"/ev["original_path"])
                        require(frozen_record["source_id"] == ev["source_id"],"Projection source differs")
                        frozen_record["source_id"] = ev["anonymous_id"]
                        require(json.loads(z.read(ev["output_path"])) == frozen_record,"Source changes exceed its anonymous ID")
                require(len(c["facts"])==len(source_input["fact_source_ids"]) and len(c["originals"])>0,
                        "Required facts or original images not carried")
                observable[(pack["window"],internal["family_id"],internal["condition"])]={
                    "task":c["task"], "works":[[p["sha256"] for p in w["pages"]] for w in public],
                    "description":[w["external_description"] for w in c["materials"]],
                    "facts":[r["frozen_sha256"] for r in internal["evidence"] if r["type"]=="source"],
                    "originals":sorted(o["sha256"] for o in c["originals"])}
                suites[pack["window"]].append(source_id)
            name_suffix = (".png",".jpg")
            require({n for n in name_set if n.endswith(name_suffix) or n.startswith("facts/")}==files_to_hash.keys(),
                    "Review files include unreferenced work or source")
            seen_links = 0
            for n in name_set:
                value = z.read(n)
                if n in files_to_hash:
                    require(digest(value)==files_to_hash[n], f"Frozen media or truth bytes differ {p.name}/{n}")
                if n.endswith((".html",".json",".txt")):
                    t=value.decode("utf-8-sig")
                    try:
                        visible_text(t,allowed_ids)
                    except ValueError as error:
                        raise ValueError(f"{p.name}/{n}: {error}") from error
                    if n.endswith(".html"):
                        seen_links+=verify_links(n,t,name_set)
                        require(not APPEARANCE_LABEL.search(t), "Round label in rendered view")
        for local, source_file in (("protocol/rubric.txt","protocol/RC2_无答案评委手册.txt"),
                                   ("protocol/rubric.json","protocol/RC2_机器标尺.json")):
            with ZipFile(p) as z:
                require(digest(z.read(local))==sha(source/"reviewer_payload"/source_file),"Rubric bytes changed")
        findings.append({"window":pack["window"],"round":pack["round"],"package":p.name,
                         "inputs":len(docs),"entries":len(name_set),"links":seen_links,
                         "bound_asset_files":len(files_to_hash),"sha256":pack["sha256"],"status":"PASS"})
    require(len(findings)==10 and len(global_ids)>0,"Suite count")
    for reviewer in ("05","06"):
        require(len(suites[reviewer])==len(set(suites[reviewer]))==92
                and set(suites[reviewer])==originals.keys(), "Reviewer coverage")
        require({row["round"]:row["inputs"] for row in findings if row["window"]==reviewer}==ROUND_CASES,"Round coverage")
    controls = []
    for doc in read(private/"control_source.json"):
        fid, condition = doc["family_id"], doc["condition"]
        for reviewer in ("05","06"):
            base = observable[(reviewer,fid,"BASE")]
            test = observable[(reviewer,fid,condition)]
            require(base["facts"]==test["facts"] and base["originals"]==test["originals"], "Controls disagree on source pool")
            require(base["works"][-1]==test["works"][-1], "Third option changed")
            if condition=="ORDER":
                require(test["works"][:2]==base["works"][:2][::-1] and test["description"]==base["description"][::-1]
                        and test["task"]==base["task"],"ORDER changed more than sequence")
            elif condition=="PACK":
                require(test["works"]==base["works"] and test["task"]==base["task"]
                        and [i+1 for i,p in enumerate(zip(base["description"],test["description"])) if p[0]!=p[1]]==
                        [doc["external_text_slot"]],"PACK changed more than wrapper")
            elif condition=="RELATION":
                slot=doc["replaced_slot"]-1
                require(test["works"][slot]==doc["variant_side_sha256"] and base["works"][slot]==doc["original_side_sha256"]
                        and test["works"][1-slot]==base["works"][1-slot] and test["task"]==base["task"]
                        and test["description"]==base["description"],"RELATION wrong changed side")
            elif condition=="PRIORITY":
                require(test["works"]==base["works"] and test["description"]==base["description"] and
                        sorted(k for k in base["task"] if base["task"][k]!=test["task"][k])==["objective","value_priorities"],
                        "PRIORITY changed more than intended")
            controls.append({"window":reviewer,"family_id":fid,"condition":condition,"status":"PASS"})
    negative = []
    for name, call in [
        ("extra_coordination_file",lambda:archive_names({"case_records.json","coordinator/reference_judgments.json"},{"case_records.json"})),
        ("stable_id_in_raw_text",lambda:visible_text("W3-M001",set())),
        ("reference_field_in_visible_json",lambda:visible_text('{"reference_preference":"x"}',set())),
        ("other_round_id",lambda:visible_text("M-CAFEBABECAFEBABE",{"C-0123456789ABCDEF"})),
        ("broken_offline_asset",lambda:verify_links("index.html","<img src='absent.png'>",{"index.html"})),
    ]:
        try:
            call()
        except ValueError as e:
            negative.append({"name":name,"result":"REJECTED_AS_EXPECTED","evidence":str(e)})
        else:
            raise ValueError("Isolation negative control accepted: "+name)
    z1,z2=pixels(source,private,output)
    save(output/"controls.json",controls)
    save(output/"packages.json",findings)
    save(output/"isolation_controls.json",negative)
    result={"status":"PASS","packages":len(findings),"windows":{k:len(v) for k,v in suites.items()},
            "rounds_per_window":ROUND_CASES,"families_per_window":24,"media_pages_verified":z1,
            "actual_relation_replacements_verified":z2,"control_instances":len(controls),
            "negative_isolation_controls":len(negative),"raw_review_execution":"NOT_RUN"}
    save(output/"summary.json",result)
    print(json.dumps(result,ensure_ascii=False))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("zips",type=Path)
    p.add_argument("coordinator",type=Path)
    p.add_argument("evidence",type=Path)
    a=p.parse_args()
    audit(a.source,a.zips,a.coordinator,a.evidence)

