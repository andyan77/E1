"""Restore the two D020 original archives and verify their joined manifest/seal."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
from zipfile import ZipFile


SUBMISSION = "W3_MATERIAL_AUTHOR_04_001"
AUTHORITY = f"deliveries/W3/{SUBMISSION}"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def require(value, detail):
    if not value:
        raise ValueError(detail)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_file(path, entry):
    require(path.stat().st_size == entry["bytes"] and sha(path) == entry["sha256"],
            f"Frozen size or SHA-256 mismatch: {path}")


def extended(path):
    path = path.resolve()
    if __import__("os").name == "nt" and not str(path).startswith("\\\\?\\"):
        return Path("\\\\?\\" + str(path))
    return path


def checked_members(zipfile):
    seen = set()
    for info in zipfile.infolist():
        name = PurePosixPath(info.filename)
        key = name.as_posix().casefold()
        require(not name.is_absolute() and ".." not in name.parts and "\\" not in info.filename
                and ":" not in info.filename and not stat.S_ISLNK(info.external_attr >> 16)
                and key not in seen, f"Invalid member: {info.filename}")
        seen.add(key)
    return seen


def restore(master, downloads, destination, evidence):
    frozen = master / AUTHORITY
    index = read(frozen / "archive_reference.json")
    acceptance = read(frozen / "commander_acceptance.json")
    state = read(master / "03_STATE.json")
    require(state["state_revision"] in (14, 23) and state["semantic_version"] == "0.2.0"
            and acceptance["decision_id"] == "D020" and acceptance["material_version"] == "1.0.0"
            and acceptance["extension_spec_version"] == "E1_RC3_EXTENSION_1.0.1", "Unexpected basis")
    material = index["material_archive"]
    parts = material["parts"]
    require([x["sequence"] for x in parts] == list(range(9)), "Part sequence does not match D020")
    dest = extended(destination)
    require(not dest.exists(), "Restore directory must be new")
    pool_path = downloads / material["filename"]
    byte_counts = []
    full = hashlib.sha256()
    with pool_path.open("xb") as combined:
        for p in parts:
            digest, size = hashlib.sha256(), 0
            with (downloads / p["filename"]).open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
                    full.update(chunk)
                    combined.write(chunk)
                    size += len(chunk)
            require(size == p["bytes"] and digest.hexdigest() == p["sha256"], p["filename"])
            byte_counts.append({**p, "actual_bytes": size, "actual_sha256": digest.hexdigest()})
    require(full.hexdigest() == material["sha256"] and pool_path.stat().st_size == material["bytes"],
            "Reconstructed archive differs from frozen original")
    other = next(x for x in index["remote_files"] if x["filename"] == "W3_COORDINATOR_SEALED.zip")
    other_path = downloads / other["filename"]
    verify_file(other_path, other)
    with ZipFile(pool_path) as m, ZipFile(other_path) as c:
        ma, ca = checked_members(m), checked_members(c)
        require(len(ma) == material["member_count"] and len(ca) == 101 and not ma & ca,
                "Zip scope/member coverage changed")
        m.extractall(dest)
        c.extractall(dest)
    root = dest / SUBMISSION
    require(sha(root / "MANIFEST.json") == index["author_manifest_sha256"], "Manifest differs")
    manifest = read(root / "MANIFEST.json")["files"]
    require(len(manifest) == 631
            and {row["path"] for row in manifest} ==
            {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name != "MANIFEST.json"},
            "Manifest coverage differs")
    for row in manifest:
        verify_file(root / row["path"], row)
    seal_file = root / "coordinator/REFERENCE_SEAL.json"
    require(sha(seal_file) == index["author_reference_seal_sha256"] == acceptance["reference_seal_sha256"],
            "Author seal differs")
    seal = read(seal_file)
    require(len(seal["files"]) == 35 and seal["sealed_before_actual_blind_review"], "Seal scope differs")
    for row in seal["files"]:
        verify_file(root / row["path"], row)
    ref_sha = sha(root / "coordinator/reference_judgments.json")
    require(ref_sha == acceptance["reference_judgments_sha256"], "Reference judgments differ")
    save(evidence, {"status": "PASS", "revision": state["state_revision"], "decision": "D020", "material_archive": material["sha256"],
                    "coordinator_archive": other["sha256"], "parts": byte_counts, "manifest_files": len(manifest),
                    "seal_members": len(seal["files"]), "reference_seal": sha(seal_file), "reference_judgments": ref_sha})
    print(f"PASS | 9 raw parts | {len(manifest)} files | {len(seal['files'])} sealed records")
    return root


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("master", type=Path)
    p.add_argument("downloads", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("evidence", type=Path)
    a = p.parse_args()
    restore(a.master, a.downloads, a.destination, a.evidence)

