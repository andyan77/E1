#!/usr/bin/env python3
"""Verify the E1 RC3 handoff snapshot using only Python's standard library."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

CORE = ('00_START_HERE.md', '01_IMPLEMENTATION_PLAN.md', '02_SEMANTIC_CONTRACT.md', '03_STATE.json')
BASELINE = 'baseline/E1_RC2.7_完整交付.zip'
OUTER_SHA = '25459b17988c3b3faeb8b4a08b5119dff87c3a452fed6446a06849713ea93fde'
INNER_SHA = '822e5bf328bd8efedf005ea5669f47a150bba0ecbe5533db6d4a1885ed2392de'
STATUSES = ('QUEUED', 'READY', 'WORKING', 'SUBMITTED', 'REVISION', 'ACCEPTED')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(stream.read()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, help='JSON receipt path outside the project root')
    args = parser.parse_args()
    root, errors = args.root.resolve(), []
    def check(ok, message):
        if not ok: errors.append(message)
    check(not args.root.is_symlink() and root.is_dir(), '项目根目录须为实际存在的普通目录')

    def safe_path(value):
        if not isinstance(value, str) or not value or '\\' in value or (len(value) > 1 and value[1] == ':'):
            raise ValueError(f'无效相对路径：{value!r}')
        rel = PurePosixPath(value)
        if rel.is_absolute() or '..' in rel.parts or value != rel.as_posix() or value == '.':
            raise ValueError(f'越界或非规范路径：{value!r}')
        path = root.joinpath(*rel.parts)
        if not path.resolve().is_relative_to(root): raise ValueError(f'路径越界：{value}')
        if any(root.joinpath(*rel.parts[:i]).is_symlink() for i in range(1, len(rel.parts) + 1)):
            raise ValueError(f'符号链接：{value}')
        return path

    def read_json(name):
        try:
            value = json.loads(safe_path(name).read_text(encoding='utf-8-sig'))
            if not isinstance(value, dict): raise ValueError('根对象须为 JSON object')
            return value
        except (OSError, ValueError) as exc:
            errors.append(f'{name}：{exc}')
            return {}

    for name in (*CORE, BASELINE, 'MANIFEST.json'):
        try:
            check(safe_path(name).is_file(), f'缺少必需文件：{name}')
        except ValueError as exc:
            errors.append(str(exc))
    state, manifest = read_json('03_STATE.json'), read_json('MANIFEST.json')
    required = 'project_id release_id state_revision semantic_version professional_rubric_version extension_spec_version repository_url command_document_url collaboration_folder_url commander_session baseline tasks next_tasks decisions updated_at'.split()
    for key in required:
        check(key in state, f'STATE 缺少字段：{key}')
    check(state.get('project_id') == 'E1_RC3', 'STATE project_id 须为 E1_RC3')
    check(type(state.get('state_revision')) is int and state['state_revision'] > 0, 'STATE state_revision 须为正整数')
    for key in 'project_id release_id semantic_version professional_rubric_version extension_spec_version repository_url command_document_url collaboration_folder_url commander_session updated_at'.split():
        check(isinstance(state.get(key), str) and bool(state[key].strip()), f'STATE {key} 须为非空字符串')
    check(isinstance(state.get('decisions'), list), 'STATE decisions 须为数组')
    for name in CORE[:3]:
        try:
            content = safe_path(name).read_text(encoding='utf-8-sig')
            if name == CORE[0]:
                for label, key in [('状态修订', 'state_revision'), ('语义版本', 'semantic_version'), ('发布版本', 'release_id')]:
                    check(f'{label}：{state.get(key)}' in {line.strip() for line in content.splitlines()}, f'{name} 的 {label} 与 STATE 不一致')
            elif not isinstance(state.get('semantic_version'), str) or not state['semantic_version'] or state['semantic_version'] not in content:
                errors.append(f'{name} 缺少当前语义版本')
        except (OSError, ValueError) as exc:
            errors.append(f'{name}：{exc}')
    tasks = state.get('tasks', [])
    if not isinstance(tasks, list):
        errors.append('STATE tasks 须为数组')
        tasks = []
    by_id = {}
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get('task_id'), str) or not task['task_id']:
            errors.append('任务须为包含非空 task_id 的对象')
            continue
        task_id = task['task_id']
        check(task_id not in by_id, f'重复 task_id：{task_id}')
        by_id[task_id] = task
        for key in ('owner_role', 'status', 'depends_on', 'accepted_submission', 'next_action'):
            check(key in task, f'{task_id} 缺少字段：{key}')
        check(task.get('status') in STATUSES, f'{task_id} 状态无效')
    for task_id, task in by_id.items():
        deps = task.get('depends_on')
        if not isinstance(deps, list) or any(not isinstance(dep, str) for dep in deps):
            errors.append(f'{task_id} depends_on 须为字符串数组')
            continue
        for dep in deps:
            if dep not in by_id or dep == task_id:
                errors.append(f'{task_id} 依赖无效：{dep}')
            elif task.get('status') == 'READY' and by_id[dep].get('status') != 'ACCEPTED':
                errors.append(f'{task_id} 为 READY，但依赖 {dep} 尚未 ACCEPTED')
    graph = {key: {dep for dep in task.get('depends_on', []) if isinstance(dep, str) and dep in by_id} for key, task in by_id.items() if isinstance(task.get('depends_on'), list)}
    while graph:
        resolved = {key for key, deps in graph.items() if not deps}
        if not resolved:
            errors.append(f'任务依赖存在循环：{sorted(graph)}')
            break
        graph = {key: deps - resolved for key, deps in graph.items() if key not in resolved}
    next_tasks = state.get('next_tasks')
    if not isinstance(next_tasks, list) or any(not isinstance(item, str) for item in next_tasks):
        errors.append('STATE next_tasks 须为字符串数组')
    else:
        for task_id in next_tasks:
            check(by_id.get(task_id, {}).get('status') in ('READY', 'WORKING', 'REVISION'), f'next_tasks 中 {task_id} 不处于可接续状态')
    check(manifest.get('schema') == 'E1_MANIFEST_V1', 'MANIFEST schema 须为 E1_MANIFEST_V1')
    for key in ('release_id', 'state_revision', 'semantic_version'):
        check(type(manifest.get(key)) is type(state.get(key)) and manifest.get(key) == state.get(key), f'MANIFEST {key} 与 STATE 不一致')
    entries, expected, actual, hashes = manifest.get('files'), set(), set(), {}
    if not isinstance(entries, list):
        errors.append('MANIFEST files 须为数组')
        entries = []
    for entry in entries:
        try:
            if not isinstance(entry, dict): raise ValueError('清单条目须为对象')
            name = entry.get('path')
            path = safe_path(name)
            if name in expected: raise ValueError(f'重复清单条目：{name}')
            expected.add(name)
            if not path.is_file(): raise ValueError(f'清单文件不存在：{name}')
            hashes[name] = sha256(path)
            if entry.get('sha256') != hashes[name] or type(entry.get('bytes')) is not int or entry['bytes'] != path.stat().st_size:
                errors.append(f'清单摘要或大小不符：{name}')
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
    for path in root.rglob('*'):
        rel = path.relative_to(root)
        if path.is_symlink():
            errors.append(f'符号链接：{rel.as_posix()}')
        elif path.is_file() and rel.as_posix() != 'MANIFEST.json' and '__pycache__' not in rel.parts and path.suffix != '.pyc':
            actual.add(rel.as_posix())
    check(expected == actual, f'清单集合不符；未登记={sorted(actual - expected)}；多登记={sorted(expected - actual)}')
    baseline = state.get('baseline', {})
    check(isinstance(baseline, dict) and baseline.get('path') == BASELINE and baseline.get('sha256') == OUTER_SHA and baseline.get('calibration_zip_sha256') == INNER_SHA, 'STATE baseline 与固定 RC2.7 基线不一致')
    try:
        path = safe_path(BASELINE)
        outer_sha = sha256(path)
        check(outer_sha == OUTER_SHA, 'RC2.7 外层原包摘要不符')
        if outer_sha == OUTER_SHA:
            with ZipFile(path) as archive:
                check(hashlib.sha256(archive.read('E1_图谱集成校准材料_RC2.7.zip')).hexdigest() == INNER_SHA, 'RC2.7 内层校准 ZIP 摘要不符')
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        errors.append(f'基线读取失败：{exc}')
    for name in CORE:
        if name not in hashes:
            try:
                hashes[name] = sha256(safe_path(name))
            except (OSError, ValueError): hashes[name] = None
    check(not args.output or not args.output.resolve().is_relative_to(root), 'JSON 回执须输出到项目目录外，以保持 MANIFEST 对应的文件集合')
    receipt = {'status': 'FAIL' if errors else 'PASS', 'checked_at': datetime.now(timezone.utc).isoformat(), 'release_id': state.get('release_id'), 'state_revision': state.get('state_revision'), 'semantic_version': state.get('semantic_version'), 'files_checked': len(actual), 'core_sha256': {name: hashes.get(name) for name in CORE}, 'errors': errors}
    if args.output and not args.output.resolve().is_relative_to(root):
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        except OSError as exc:
            errors.append(f'回执保存失败：{exc}')
    print('FAIL\n' + '\n'.join(f'- {error}' for error in errors) if errors else f'PASS | {state.get("release_id")} | revision {state.get("state_revision")} | {len(actual)} files')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
