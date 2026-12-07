#!/usr/bin/env python3
"""P1b: draft the restored task-level state fields from the frozen Drive revision-24 state.

Read-only on both inputs. Paths that exist in the public tree are kept as-is; paths that exist only
inside the Drive revision-24 archive become ``asset:E1-REV24-MAIN#<path>``. Google locators become opaque asset ids whose mapping is written to a private index outside the public tree.
A restored value that the public gate classifies as blind or private structured data (same marker as
G1) is withheld: only a pointer into the frozen revision-24 state and the digest of the original value
are published.

Historical P1b tool: ``--public-root`` must hold the revision-24 projection (main before D032). The
formal state now carries the restored fields, so running it on the current tree fails by design.
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

ASSET = 'asset:E1-REV24-MAIN#'
# Differences permitted between the frozen Drive state and the public projection (P1a mapping).
LOCATOR_FIELDS = {'repository_url', 'command_document_url', 'collaboration_folder_url'}
EXPECTED_RESTORED = {
    'W1': {'acceptance_record', 'accepted_batches', 'all12_coverage_index', 'progress'},
    'C1': {'acceptance_record'},
    'W2': {'acceptance_record', 'archive_reference', 'author_delivery_status', 'closed_revision',
           'frozen_spec_index', 'independent_review', 'intake_record', 'revision_checklist',
           'revision_decision', 'revision_submission', 'submitted_receipt'},
    'C2': {'acceptance_record', 'accepted_spec_index', 'archive_reference', 'execution_handoff'},
    'W3': {'anonymization', 'blind_review_status', 'engineering_stage1', 'execution_base_revision',
           'execution_basis_decision', 'execution_handoff', 'execution_window', 'material_authoring',
           'professional_review', 'review_dispatch', 'revision_decision', 'targeted_revision',
           'unblinding_checkpoint'},
    'W4': {'execution_model_reference'}, 'M1': {'execution_model_reference'}, 'R1': {'execution_model_reference'},
}
EXPECTED_EVIDENCE_EXTRA = {'next_task', 'domain_effectiveness'}
PATH_RE = re.compile(r'deliveries/[^"\s，、；）]+')
GOOGLE_RE = re.compile(r'https://(?:drive|docs)\.google\.com/[^\s"）)]+')
LOCATORS = {}
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import REFERENCE_MARKER  # noqa: E402  (same classifier as the public G1 gate)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf8')


def publishable(value, pointer, public_root, unresolved):
    """Rewrite paths and locators; withhold the value if it still carries blind structured data."""
    out = rewrite(value, public_root, unresolved)
    if REFERENCE_MARKER.search(json.dumps(out, ensure_ascii=False, indent=2).encode('utf8')):
        return {'withheld': 'BLIND_OR_PRIVATE_STRUCTURED_DATA', 'asset_ref': 'asset:E1-REV24-MAIN#03_STATE.json',
                'json_pointer': pointer, 'sha256': hashlib.sha256(canonical(value)).hexdigest()}
    return out


def rewrite(value, public_root, unresolved):
    if isinstance(value, dict):
        return {k: rewrite(v, public_root, unresolved) for k, v in value.items()}
    if isinstance(value, list):
        return [rewrite(v, public_root, unresolved) for v in value]
    if not isinstance(value, str):
        return value
    def loc(m):
        url = m.group(0)
        key = 'asset:E1-LOC-' + hashlib.sha256(url.encode()).hexdigest()[:12]
        LOCATORS[key] = url
        return key
    value = GOOGLE_RE.sub(loc, value)
    def sub(m):
        path = m.group(0)
        if (public_root / path).exists():
            return path
        unresolved.add(path)
        return ASSET + path
    return PATH_RE.sub(sub, value)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--drive-state', type=Path, required=True)
    ap.add_argument('--drive-state-sha256', required=True)
    ap.add_argument('--public-root', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--private-index', type=Path, required=True, help='Locator mapping; must be outside the public tree.')
    a = ap.parse_args()
    if a.private_index.resolve().is_relative_to(a.public_root.resolve()):
        sys.exit('Private index must be written outside the public tree')
    raw = a.drive_state.read_bytes()
    if hashlib.sha256(raw).hexdigest() != a.drive_state_sha256:
        sys.exit('Drive state digest mismatch')
    drive = json.loads(raw)
    public = json.loads((a.public_root / '03_STATE.json').read_text(encoding='utf-8'))
    if set(drive) != set(public):
        sys.exit('top-level field sets differ')
    for k in set(drive) - LOCATOR_FIELDS - {'tasks', 'evidence_results'}:
        if drive[k] != public[k]:
            sys.exit(f'top-level field {k} differs')
    ptasks = {t['task_id']: t for t in public['tasks']}
    if [t['task_id'] for t in drive['tasks']] != [t['task_id'] for t in public['tasks']]:
        sys.exit('task id sets or order differ')
    unresolved, restored = set(), {}
    for task in drive['tasks']:
        if set(ptasks[task['task_id']]) - set(task):
            sys.exit(f"{task['task_id']} has public-only fields")
        extra = {k: v for k, v in task.items() if k not in ptasks[task['task_id']]}
        if set(extra) != EXPECTED_RESTORED.get(task['task_id'], set()):
            sys.exit(f"{task['task_id']} restored field set differs from the P1a mapping")
        for k in set(task) & set(ptasks[task['task_id']]):
            if task[k] != ptasks[task['task_id']][k]:
                sys.exit(f"{task['task_id']}.{k} differs between Drive and public state")
        if extra:
            index = [t['task_id'] for t in drive['tasks']].index(task['task_id'])
            restored[task['task_id']] = {k: publishable(v, f'/tasks/{index}/{k}', a.public_root, unresolved)
                                         for k, v in extra.items()}
    evidence = {}
    if len(drive['evidence_results']) != len(public['evidence_results']):
        sys.exit('evidence_results length differs')
    for i, (d_ent, p_ent) in enumerate(zip(drive['evidence_results'], public['evidence_results'])):
        for k in set(d_ent) & set(p_ent):
            if d_ent[k] != p_ent[k]:
                sys.exit(f'evidence_results[{i}].{k} differs')
        if set(p_ent) - set(d_ent):
            sys.exit(f'evidence_results[{i}] has public-only fields')
        extra = {k: v for k, v in d_ent.items() if k not in p_ent}
        if set(extra) - EXPECTED_EVIDENCE_EXTRA:
            sys.exit(f'evidence_results[{i}] has unexpected restored fields')
        if extra:
            evidence[str(i)] = {k: publishable(v, f'/evidence_results/{i}/{k}', a.public_root, unresolved)
                                for k, v in extra.items()}
    if drive['decisions'] != public['decisions']:
        sys.exit('decisions differ')
    out = {
        'schema': 'E1_P1B_TASK_FIELD_DRAFT_V1',
        'source_state_sha256': a.drive_state_sha256,
        'asset_prefix': ASSET,
        'restored_fields': restored,
        'restored_evidence_fields': evidence,
        'archive_only_paths': sorted(unresolved),
        'field_count': sum(len(v) for v in restored.values()),
        'withheld': sorted(f'{t}.{k}' for t, f in restored.items() for k, v in f.items()
                           if isinstance(v, dict) and v.get('withheld')),
    }
    a.private_index.write_text(json.dumps(LOCATORS, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    a.output.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'tasks': len(restored), 'evidence_entries': len(evidence), 'fields': out['field_count'], 'archive_only_paths': len(unresolved), 'private_locators': len(LOCATORS)}))


if __name__ == '__main__':
    main()
