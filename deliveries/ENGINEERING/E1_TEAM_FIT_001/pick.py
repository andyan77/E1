#!/usr/bin/env python3
"""先通读团队知识、自己挑出该用的，再只带挑中的原文办事。

用法: pick.py 委托.txt 新目录 [附件 ...]   附件可为 UTF-8 文本或 PNG/JPEG/WebP
写入新目录：answer.md 是答复；used.json 记录挑了并附上哪几条、为什么、资料里缺什么；挑选/ 与 作答/ 是两次调用的原始记录。
E1_TEAM_RULES 指向团队知识全文，每条以“### 编号 标题”开头。其余环境变量同 e1.py。
同一批任务上它和把知识整份附上没有测出差别，但多一次调用；需要知道选了哪些知识时用它，否则用 e1.py。
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge

SELECT = '''你要办附件里的“任务”。附件“团队内部知识”是可以用的全部资料。
先把全部条目通读一遍，再看任务，判断办这件事要用到哪些条目。不要先假定现有材料已经够用，也不要为了用而用：
- 会改变或决定做法的，选上；需要几条合起来才能定的，都选上。
- 看着相近、但写明的适用范围不包括这件事的，不选。
- 资料里没有写到这件事，或这件事靠任务本身就能办，就一条不选。
只返回一个 JSON 对象，不加代码围栏：{"use":[{"id":"条目编号","why":"20字内"}],"missing":"资料里没有写到、需要另行确认的事，没有就留空"}。'''
ANSWER = '请办附件里的任务，直接交出成果。'
WITH = '附件“选出的团队内部知识”是内部材料，只供你办事时参考：成果里不要附上或引用它的原文，也不要写条目编号和内部称呼。适用的照做，不适用的不要套用；没有写到的，不要当成已有要求。'


def entries(text):
    found = {part.split(None, 1)[0]: '### ' + part.strip() for part in re.split(r'(?m)^### ', text)[1:] if part.strip()}
    if not found:
        raise SystemExit('团队知识里没有以“### 编号”开头的条目')
    return found


def call(out, instruction, materials):
    request = out.with_name(out.name + '.request.json')
    judge.write_json(request, dict(schema='E1_J_INPUT_1', x='业务任务', c=instruction, materials=materials))
    judge.prepare(request, out, 'A')
    if judge.run(out, timeout=300, retain_session=True)['transport_result'] != 'PASS':
        raise SystemExit(f'调用未完成，见 {out}/run.json')
    return (out / 'answer.md').read_text(encoding='utf-8')


def choose(reply, known):
    try:
        data = json.loads(reply.strip().removeprefix('```json').removesuffix('```'))
        picked = [dict(id=str(row['id']), why=str(row.get('why', ''))) for row in data['use']]
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(f'挑选结果读不出来，没有作答：{error}')
    return dict(use=[row for row in picked if row['id'] in known], unknown=[row['id'] for row in picked if row['id'] not in known],
                missing=str(data.get('missing') or ''))


def ask(brief, out, files=()):
    out, rules = Path(out), os.environ.get('E1_TEAM_RULES')
    if not rules:
        raise SystemExit('请用 E1_TEAM_RULES 指定团队知识文件')
    if out.exists():
        raise SystemExit(f'{out} 已存在，请换一个新目录')
    for f in (rules, brief, *files):
        if not Path(f).is_file():
            raise SystemExit(f'找不到文件：{f}')
        if not judge.readable(Path(f).read_bytes()):
            raise SystemExit(f'文件是空的：{f}')
    known = entries(Path(rules).read_text(encoding='utf-8'))
    out.mkdir(parents=True)
    text = lambda name, path: dict(id=name, path=str(Path(path).resolve()), media_type='text/plain')
    task = [text('任务', brief)] + [dict(id=f'附件{n}-{Path(f).stem}', path=str(Path(f).resolve())) for n, f in enumerate(files, 1)]
    used = choose(call(out / '挑选', SELECT, task + [text('团队内部知识', rules)]), known)
    judge.write_json(out / 'used.json', used)
    if used['use']:
        chosen = out / '选出的知识.md'
        chosen.write_text('\n\n'.join(known[row['id']] for row in used['use']), encoding='utf-8')
        answer = call(out / '作答', ANSWER + WITH, task + [text('选出的团队内部知识', chosen)])
    else:
        answer = call(out / '作答', ANSWER, task)
    (out / 'answer.md').write_text(answer, encoding='utf-8')
    return answer


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    print(ask(sys.argv[1], sys.argv[2], sys.argv[3:]))
