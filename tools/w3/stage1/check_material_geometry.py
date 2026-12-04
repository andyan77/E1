"""Measure image placement in the frozen atlas and fit against registered originals."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import fitz
import numpy as np
from PIL import Image, ImageOps


RESAMPLE = Image.Resampling.LANCZOS
PIXEL_PROBE = (160, 160)
# Screening tolerance for PDF/pixel rounding, not a professional threshold.
RATIO_TOLERANCE = 0.02


def read(path):
    return json.loads(path.read_bytes())


def rgb(image):
    return np.asarray(image.convert("RGB"), dtype=np.float32)


def mae(a, b):
    return float(np.abs(a - b).mean())


def inspect(root):
    payload = root / "reviewer_payload"
    materials = read(root / "coordinator/material_map.json")["materials"]
    originals = {x["original_id"]: x for x in read(payload / "originals_index.json")["originals"]}
    atlas = fitz.open(payload / materials[0]["path"])

    @lru_cache(maxsize=66)
    def source(original_id):
        return Image.open(payload / originals[original_id]["path"]).convert("RGB")

    @lru_cache(maxsize=66)
    def probe(original_id):
        return rgb(source(original_id).resize(PIXEL_PROBE, RESAMPLE))

    @lru_cache(maxsize=256)
    def embedded_probe(xref):
        image = Image.open(BytesIO(atlas.extract_image(xref)["image"]))
        return rgb(image.resize(PIXEL_PROBE, RESAMPLE))

    rows = []
    for material in materials:
        for entry in material["page_images"]:
            page = atlas[entry["atlas_page"] - 1]
            imgfile = payload / entry["path"]
            png = Image.open(imgfile).convert("RGB")
            assert sha256(imgfile.read_bytes()).hexdigest() == entry["sha256"]
            width_scale, height_scale = png.width / page.rect.width, png.height / page.rect.height
            boxes = {e["element_id"]: e["box_pixels"] for e in material["element_positions"]
                     if e["page"] == entry["page_in_material"] and e["type"] == "image"}
            seen = set()
            for image in page.get_image_info(xrefs=True):
                x0, y0, x1, y1 = image["bbox"]
                actual = [x0 * width_scale, y0 * height_scale, (x1 - x0) * width_scale, (y1 - y0) * height_scale]
                def centered_in(box):
                    x,y,w,h = actual
                    bx,by,bw,bh = box
                    return (abs(x+w/2-bx-bw/2) <= 2 and abs(y+h/2-by-bh/2) <= 2
                            and w <= bw+2 and h <= bh+2)

                candidates = [name for name, box in boxes.items() if centered_in(box)]
                nearest = candidates[0] if len(candidates) == 1 and candidates[0] not in seen else None
                box_error = max(abs(a-b) for a,b in zip(actual,boxes[nearest])) if nearest is not None else None
                if nearest is not None:
                    seen.add(nearest)
                sx, sy = actual[2] / image["width"], actual[3] / image["height"]
                factor = sx / sy
                raster = embedded_probe(image["xref"]) if image["xref"] else None
                matches = sorted((mae(raster, probe(i)), i) for i in material["source_original_ids"]) if raster is not None else []
                best = matches[0][1] if matches else None
                fit = None
                if best:
                    original = source(best)
                    x, y, w, h = map(round, actual)
                    target = rgb(png.crop((x,y,x+w,y+h)))
                    fitted = Image.new("RGB",(w,h),"white")
                    scaled = ImageOps.contain(original,(w,h),RESAMPLE)
                    fitted.paste(scaled,((w-scaled.width)//2,(h-scaled.height)//2))
                    fit = {
                        "full_frame_stretch_mae": mae(target, rgb(original.resize((w,h),RESAMPLE))),
                        "center_crop_cover_mae": mae(target, rgb(ImageOps.fit(original,(w,h),RESAMPLE))),
                        "center_contain_white_mae": mae(target,rgb(fitted)),
                        "original_dimensions": list(original.size), "contain_content_dimensions": list(scaled.size),
                        "original_width_to_height_scale_factor": (w / original.width) / (h / original.height),
                    }
                rows.append({"family": material["author_family_id"], "material": material["material_id"],
                             "page": entry["page_in_material"], "atlas_page": entry["atlas_page"],
                             "png": entry["path"], "png_sha256": entry["sha256"], "element": nearest,
                             "declared_xywh": boxes.get(nearest), "actual_xywh": actual,
                             "declared_box_max_delta_pixels": box_error,
                             "embedded_dimensions": [image["width"],image["height"]],
                             "pdf_pixel_to_png_scales": [sx,sy], "horizontal_to_vertical_scale_factor": factor,
                             "embedded_anisotropy_flag": abs(factor - 1) > RATIO_TOLERANCE,
                             "nearest_registered_original": best,
                             "original_sha256": originals[best]["sha256"] if best else None,
                             "declared_box_candidates": candidates,
                             "embedded_to_original_candidates_mae": matches, "fits": fit})
            for element in boxes.keys() - seen:
                rows.append({"family": material["author_family_id"], "material": material["material_id"],
                             "page": entry["page_in_material"], "atlas_page": entry["atlas_page"],
                             "element": element, "declared_xywh": boxes[element], "pdf_image_binding": "UNRESOLVED"})
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    rows = inspect(args.root)
    flags = [r for r in rows if r.get("embedded_anisotropy_flag")]
    summary = {"image_instances": sum("embedded_dimensions" in r for r in rows),
               "pages_scanned":len({(r["material"],r["page"]) for r in rows}),
               "materials_scanned":len({r["material"] for r in rows}),
               "unmatched_actual_placements":sum("embedded_dimensions" in r and r["element"] is None for r in rows),
               "unresolved_declared_boxes": sum("pdf_image_binding" in r for r in rows),
               "flagged_instances": len(flags), "flagged_by_family": dict(Counter(r["family"] for r in flags)),
               "screening_relative_tolerance": RATIO_TOLERANCE,
               "fit_unit": "mean absolute RGB error, per channel; lower fits better",
               "placement_source": "PDF image transform, mapped to frozen PNG pixel coordinates",
               "disposition": "Engineering geometry evidence. Original match by RGB error is diagnostic; professional disposition pending."}
    args.output.write_text(json.dumps({"summary":summary,"images":rows}, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
