"""Content-addressed source resolution for RC3 JSON records."""
import hashlib
import json
import re
from pathlib import Path, PurePosixPath


class ContractError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContractError(message)


def pointer(value, path):
    if path == "":
        return value
    require(path.startswith("/"), f"Invalid JSON pointer: {path}")
    for part in path[1:].split("/"):
        require(not re.search(r"~(?![01])", part), f"Invalid escape: {path}")
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            require(re.fullmatch(r"0|[1-9][0-9]*", key), f"Invalid array index: {key}")
            key = int(key)
        value = value[key]
    return value


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Sources:
    def __init__(self, bundles, fixture=None):
        self.bundles = {k: Path(v).resolve() for k, v in bundles.items()}
        self.fixture = fixture
        self.checked = {}

    def document(self, ref):
        name = ref["path"]
        relative = PurePosixPath(name)
        require(not relative.is_absolute() and relative.as_posix() == name
                and ".." not in relative.parts and "\\" not in name and ":" not in name,
                f"Invalid bundle path: {name}")
        root = self.bundles[ref["bundle_id"]]
        path = root.joinpath(*relative.parts).resolve()
        require(path.is_relative_to(root), f"Path outside bundle: {name}")
        digest = ref["sha256"]
        if path not in self.checked:
            with path.open("rb") as stream:
                hasher = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    hasher.update(chunk)
            self.checked[path] = hasher.hexdigest()
        require(self.checked[path] == digest, f"Source SHA-256 mismatch: {path}")
        return path

    def get(self, ref):
        if "fixture_pointer" in ref:
            require(self.fixture is not None, "Fixture pointer requires a verified fixture")
            return pointer(self.fixture, ref["fixture_pointer"])
        return pointer(read_json(self.document(ref)), ref.get("pointer", ""))

    def resolves(self, ref):
        if not ref:
            return False
        try:
            self.get(ref)
            return True
        except (ValueError, KeyError, IndexError, OSError, TypeError):
            return False

