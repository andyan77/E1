"""Negative tests for restore_task_fields.py using a synthetic Drive state built from the public state.

Run: python3 -I -m unittest discover -s infra/migration -p 'test_*.py'
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import restore_task_fields as rtf  # noqa: E402


def synthetic_drive(public):
    drive = copy.deepcopy(public)
    for k in rtf.LOCATOR_FIELDS:
        drive[k] = 'https://drive.google.com/drive/folders/EXAMPLE'
    for task in drive['tasks']:
        for f in rtf.EXPECTED_RESTORED.get(task['task_id'], ()):
            task[f] = 'deliveries/EXAMPLE/archive_only.json'
    drive['evidence_results'][0]['next_task'] = 'W4'
    return drive


class RestoreTaskFieldsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.pub = self.base / 'pub'
        self.pub.mkdir()
        # The generator's input is the revision-24 projection; the formal state has since advanced (D032).
        self.public = json.loads((ROOT / 'infra/tests/fixtures/bootstrap/state.json').read_text(encoding='utf-8'))
        self.drive = synthetic_drive(self.public)

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, drive, public):
        (self.pub / '03_STATE.json').write_text(json.dumps(public, ensure_ascii=False), encoding='utf-8')
        raw = json.dumps(drive, ensure_ascii=False).encode()
        ds = self.base / 'drive.json'
        ds.write_bytes(raw)
        return subprocess.run(
            [sys.executable, '-I', str(HERE / 'restore_task_fields.py'), '--drive-state', str(ds),
             '--drive-state-sha256', hashlib.sha256(raw).hexdigest(), '--public-root', str(self.pub),
             '--output', str(self.base / 'out.json'), '--private-index', str(self.base / 'idx.json')],
            capture_output=True, text=True)

    def assertRejected(self, public, message, drive=None):
        r = self.run_tool(drive or self.drive, public)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn(message, r.stderr)

    def test_baseline_succeeds(self):
        r = self.run_tool(self.drive, self.public)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.base / 'out.json').read_text(encoding='utf-8'))
        self.assertEqual(out['field_count'], sum(len(v) for v in rtf.EXPECTED_RESTORED.values()))

    def test_blind_structured_value_is_withheld(self):
        d = copy.deepcopy(self.drive)
        w3 = next(t for t in d['tasks'] if t['task_id'] == 'W3')
        w3['review_dispatch'] = {'sealed_rounds': [{'case_id': 'C-' + '0123456789ABCDEF'}]}
        r = self.run_tool(d, self.public)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.base / 'out.json').read_text(encoding='utf-8'))
        value = out['restored_fields']['W3']['review_dispatch']
        self.assertEqual(value['withheld'], 'BLIND_OR_PRIVATE_STRUCTURED_DATA')
        self.assertEqual(value['sha256'], hashlib.sha256(rtf.canonical(w3['review_dispatch'])).hexdigest())
        self.assertNotIn('0123456789ABCDEF', (self.base / 'out.json').read_text(encoding='utf-8'))
        self.assertEqual(out['withheld'], ['W3.review_dispatch'])

    def test_revision_drift_rejected(self):
        p = copy.deepcopy(self.public)
        p['state_revision'] = 999
        self.assertRejected(p, 'top-level field state_revision differs')

    def test_extra_top_level_field_rejected(self):
        p = copy.deepcopy(self.public)
        p['extra'] = 1
        self.assertRejected(p, 'top-level field sets differ')

    def test_public_only_task_rejected(self):
        p = copy.deepcopy(self.public)
        p['tasks'].append(dict(p['tasks'][0], task_id='X9'))
        self.assertRejected(p, 'task id sets or order differ')

    def test_public_only_task_field_rejected(self):
        p = copy.deepcopy(self.public)
        p['tasks'][0]['extra_pub'] = 1
        self.assertRejected(p, 'has public-only fields')

    def test_unexpected_restored_field_rejected(self):
        d = copy.deepcopy(self.drive)
        d['tasks'][0]['surprise'] = 1
        self.assertRejected(self.public, 'restored field set differs', drive=d)

    def test_public_only_evidence_field_rejected(self):
        p = copy.deepcopy(self.public)
        p['evidence_results'][0]['extra_pub'] = 1
        self.assertRejected(p, 'has public-only fields')

    def test_unexpected_evidence_extra_rejected(self):
        d = copy.deepcopy(self.drive)
        d['evidence_results'][1]['surprise'] = 1
        self.assertRejected(self.public, 'unexpected restored fields', drive=d)


if __name__ == '__main__':
    unittest.main()
