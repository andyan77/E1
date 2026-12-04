"""Execute the explicit required control inventory, failing closed on omissions."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def validate_ids(expected, actual):
    if (not expected or len(set(expected)) != len(expected)
            or len(set(actual)) != len(actual) or set(actual) != set(expected)):
        raise ValueError(f"Control inventory mismatch: missing={sorted(set(expected) - set(actual))}; unexpected={sorted(set(actual) - set(expected))}")


def successful(result, expected_count):
    return (expected_count > 0 and result.testsRun == expected_count and result.wasSuccessful()
            and not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses)


def main():
    inventory = json.loads((ROOT / "infra/control_inventory.json").read_bytes())
    if inventory.get("schema") != "E1_REQUIRED_CONTROL_INVENTORY_V1":
        raise ValueError("Unknown control inventory schema")
    expected = []
    for row in inventory["suites"]:
        if not row["tests"] or not (ROOT / row["path"]).is_file():
            raise ValueError("Empty or missing required suite")
        expected.extend(row["tests"])
    suite = unittest.defaultTestLoader.discover(str(ROOT / "infra/tests"), pattern="test_*.py")
    validate_ids(expected, [test.id() for test in flatten(suite)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not successful(result, len(expected)):
        print("Required control failed, omitted, skipped or marked expected failure", file=sys.stderr)
        return 1
    print(f"Required controls: {result.testsRun}/{len(expected)} passed; no skips")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
