#!/usr/bin/env python3
"""用法: e1.py 委托.txt 新目录 [附件 ...]   附件可为 UTF-8 文本或 PNG/JPEG/WebP。答复写入 新目录/answer.md

E1_TEAM_RULES 指向本团队现行口径全文（私有，不随仓库提供）。E1_PRIVATE_TREE 指向要对模型隐藏的目录。
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge

RULE = ('\n\n另附本团队现行内部口径全文。适用于本件的须遵守，不适用的不要套用；成稿里不必提到口径。'
        '口径里明说是偏好、习惯的，不是必须遵守的规则，也不是专业定论：你照做或不照做，都在成稿之外用一句话说明。'
        '没有明说是偏好的，一律按规则遵守。其余取舍是你自己的专业判断，直接讲理由，不要说成口径要求。')


def ask(brief, out, files=()):
    out = Path(out)
    req = out.with_name(out.name + '.request.json')
    rules = os.environ.get('E1_TEAM_RULES')
    if not rules:
        raise SystemExit('请用 E1_TEAM_RULES 指定团队口径文件')
    if out.exists() or req.exists():
        raise SystemExit(f'{out} 已存在，请换一个新目录')
    for f in (rules, brief, *files):
        if not Path(f).is_file():
            raise SystemExit(f'找不到文件：{f}')
        if not judge.readable(Path(f).read_bytes()):
            raise SystemExit(f'文件是空的：{f}')
    out.parent.mkdir(parents=True, exist_ok=True)
    materials = [dict(id=f'附件{n}-{Path(f).stem}', path=str(Path(f).resolve())) for n, f in enumerate(files, 1)]
    materials.append(dict(id='本团队现行内部口径', path=str(Path(rules).resolve()), media_type='text/plain'))
    judge.write_json(req, dict(schema='E1_J_INPUT_1', x='同事发来的委托及附件',
                               c=Path(brief).read_text(encoding='utf-8').strip() + RULE, materials=materials))
    judge.prepare(req, out, 'A')
    result = judge.run(out, timeout=300, retain_session=True)
    if result['transport_result'] != 'PASS':
        raise SystemExit(f'调用未完成，见 {out}/run.json')
    return (out / 'answer.md').read_text(encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    print(ask(sys.argv[1], sys.argv[2], sys.argv[3:]))
