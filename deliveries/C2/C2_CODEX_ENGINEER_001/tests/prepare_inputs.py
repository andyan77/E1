"""Materialize fresh, byte-bound D017 inputs for C2 replay."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
from zipfile import ZipFile

from replay import digest, dump


def filesystem_path(path):
    path = path.resolve()
    if os.name != "nt":
        return path
    value = str(path)
    prefix = chr(92) * 2 + "?" + chr(92)
    if value.startswith(prefix):
        return path
    if value.startswith(chr(92) * 2):
        return Path(prefix + "UNC" + chr(92) + value[2:])
    return Path(prefix + value)


def open_verified(path, sha256):
    if digest(path) != sha256:
        raise ValueError(f"Archive hash mismatch: {path}")
    return ZipFile(path)


def unpack(archive, destination):
    keys = set()
    for member in archive.infolist():
        name = member.filename
        rel = PurePosixPath(name)
        windows = PureWindowsPath(name)
        key = windows.as_posix().casefold()
        if (rel.is_absolute() or windows.drive or "\\" in name or ".." in rel.parts
                or any(":" in part for part in rel.parts) or stat.S_ISLNK(member.external_attr >> 16) or key in keys):
            raise ValueError(f"Invalid archive entry: {name}")
        keys.add(key)
    archive.extractall(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master-zip", type=Path, required=True)
    parser.add_argument("--w2-r001-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = filesystem_path(args.output)
    root.mkdir(parents=True, exist_ok=False)
    inputs = {
        "master": "f9717079e04438a646918e62658995c946277b197998213e45c3d20218a974e7",
        "r001": "6847550d08c4aff3c2252cf490ea05effbac9ebfae0d1a4f25b22b08f4645964",
        "r002": "aba29c848afd5335f1b2f45db6070f4063015d9acc270b506ea0412692bff5e6",
        "outer_rc27": "25459b17988c3b3faeb8b4a08b5119dff87c3a452fed6446a06849713ea93fde",
        "inner_rc27": "822e5bf328bd8efedf005ea5669f47a150bba0ecbe5533db6d4a1885ed2392de",
    }
    for path, key, dest in (
        (args.master_zip, "master", root / "master"),
        (args.w2_r001_zip, "r001", root / "w2"),
        (root / "master/deliveries/W2/W2_WEB_AUTHOR_02_R_002/W2_WEB_AUTHOR_02_R_002.zip", "r002", root / "w2"),
    ):
        with open_verified(path, inputs[key]) as archive:
            unpack(archive, dest)
    outer = root / "master/baseline/E1_RC2.7_完整交付.zip"
    calibration_zip = root / "rc27.zip"
    with open_verified(outer, inputs["outer_rc27"]) as archive:
        calibration_zip.write_bytes(archive.read("E1_图谱集成校准材料_RC2.7.zip"))
    with open_verified(calibration_zip, inputs["inner_rc27"]) as archive:
        unpack(archive, root / "baseline")
    for name in ("W2_WEB_AUTHOR_02_R_001", "W2_WEB_AUTHOR_02_R_002"):
        bundle = root / "w2" / name
        manifest = json.loads((bundle / "MANIFEST.json").read_text(encoding="utf-8"))
        for row in manifest["files"]:
            path = bundle / row["path"]
            if path.stat().st_size != row["bytes"] or digest(path) != row["sha256"]:
                raise ValueError(f"W2 manifest mismatch: {path}")
    dump(root / "input_binding.json", inputs)
    print(json.dumps(inputs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

