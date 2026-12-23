#!/usr/bin/env python3
"""视觉把关：拦下水准不够或商品画错的图。

两名互不相通的评审只要有一名没判“对标头部品牌”，或指出商品画错，就拦下。
没拦下只表示没发现问题，不证明达到头部品牌水准，也不证明商品全对。

用法: gate.py 新目录 图片... [--product 商品说明.txt --ref 商品图...]
结果写入 新目录/result.json，并打印中文小结。任何一次调用失败、漏图或模型不符都报错退出，不给部分结论。

图片会发给 Claude。只传已获准发送的图片。
"""
import argparse
import base64
import concurrent.futures as cf
import io
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge

MODEL = 'claude-opus-5-6'
LEVELS = ['挡下', '可用', '对标']
BATCH = 12

QUALITY = '''你是时装视觉的独立评审。下面每张图都准备作为品牌的正式形象图对外发布。把它放在国际一线、知名独立设计师和各细分领域头部品牌的正式 lookbook 与形象大片中间看，给出一档：
- 挡下：明显够不上正式发布。选角、场景、搭配、造型或摄影有明显问题，像模板化的电商图或促销图；或者手指、肢体、物件结构、透视有发布后会被看出来的错误。
- 可用：没有明显毛病，可以发布，但放进头部品牌的正式作品里会显得弱。
- 对标：放进头部品牌的正式作品里不掉档次。说得出具体理由才给这一档。

要求：
- 每张单独判断，不为拉开差距而凑数。可以全部挡下，也可以全部对标。
- 题材、风格、品牌、价位，以及模特的年龄、体型、肤色、长相美丑都不算理由。选角只看人物的气质和辨识度是否与服装、场景、形象主张相配。
- 不猜图片是否由 AI 生成，也不拿它当理由。不猜品牌。
- why 写定档的主要依据，gap 写离头部品牌最明显的一处差距；判对标时写最可能被挑剔的一处。都只说画面里看得见的，各 40 字内。'''

PRODUCT = '''你负责核对商品有没有画走样。先给出商品资料和商品图，后面是待核对的成片。逐张判断：买家拿到实物，会不会觉得和图上不是同一件？
- 错：看得清的地方与商品资料或商品图不符，会误导买家。例如袖型、领型、开合方式、长度、颜色、面料表面不同。画面里出现的原料、道具若与本款材质矛盾，也算错。
- 对：看得清的地方都相符。
- 光线造成的冷暖变化、衣服敞开或系紧、被动作遮住的部分不算错，看不清的写进 unclear。
不评价好不好看，不猜是否由 AI 生成。wrong 写错在哪里，没有就留空。'''


def picture(path):
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((1500, 1500))
        buffer = io.BytesIO()
        im.save(buffer, 'JPEG', quality=92)
    return {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg',
                                        'data': base64.b64encode(buffer.getvalue()).decode()}}


def table(ids, row):
    """每张图必有一项，由结构约束，不靠模型自觉。"""
    return {'type': 'object', 'additionalProperties': False, 'required': list(ids), 'properties': {i: row for i in ids}}


def record(**fields):
    return {'type': 'object', 'additionalProperties': False, 'required': list(fields), 'properties': fields}


TEXT, LEVEL = {'type': 'string'}, {'type': 'string', 'enum': LEVELS}


def ask(system, content, schema):
    """一次独立会话：没有文件、命令和联网工具，不读项目规则、设置和记忆，不留会话。"""
    command = ['claude', '-p', '--model', MODEL, '--system-prompt', system, '--setting-sources', '',
               '--strict-mcp-config', '--tools', '', '--disable-slash-commands', '--no-session-persistence',
               '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose',
               '--json-schema', json.dumps(schema, ensure_ascii=False)]
    message = json.dumps({'type': 'user', 'message': {'role': 'user', 'content': content}}, ensure_ascii=False) + '\n'
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(command, input=message, text=True, capture_output=True, timeout=600, cwd=empty)
    events = [json.loads(line) for line in done.stdout.splitlines() if line.startswith('{')]
    models = {e['message'].get('model') for e in events if e.get('type') == 'assistant'}
    final = [e for e in events if e.get('type') == 'result']
    if done.returncode or not final or final[-1].get('is_error') or not final[-1].get('structured_output'):
        raise RuntimeError('评审调用失败：' + str((final and final[-1].get('result')) or done.stderr or done.stdout)[-300:])
    if models != {MODEL}:
        raise RuntimeError(f'实际模型不符：{models}')
    answer = final[-1]['structured_output']
    missing = set(schema['required']) - set(answer)
    if missing or any(set(schema['properties'][k].get('required', [])) - set(answer[k]) for k in answer):
        raise RuntimeError(f'评审漏答：{missing or "图片"}')
    return answer


def quality(pictures, seed):
    """一名评审看一批图。图片重新编号并打乱，不透露文件名。"""
    order = list(pictures)
    random.Random(seed).shuffle(order)
    ids = {f'{n:02d}': p for n, p in enumerate(order, 1)}
    content = [part for i, p in ids.items() for part in ({'type': 'text', 'text': f'图 {i}'}, picture(p))]
    answer = ask(QUALITY, content, table(ids, record(level=LEVEL, why=TEXT, gap=TEXT)))
    return {ids[i]: row for i, row in answer.items()}


def product(pictures, text, refs, seed):
    order = list(pictures)
    random.Random(seed).shuffle(order)
    ids = {f'{n:02d}': p for n, p in enumerate(order, 1)}
    content = [{'type': 'text', 'text': '商品资料：\n' + text}]
    content += [part for n, r in enumerate(refs, 1) for part in ({'type': 'text', 'text': f'商品图 {n}'}, picture(r))]
    content += [part for i, p in ids.items() for part in ({'type': 'text', 'text': f'成片 {i}'}, picture(p))]
    answer = ask(PRODUCT, content, table(ids, record(verdict={'type': 'string', 'enum': ['对', '错']}, wrong=TEXT, unclear=TEXT)))
    return {ids[i]: row for i, row in answer.items()}


def gate(pictures, text=None, refs=()):
    pictures = [str(p) for p in pictures]
    batches = [pictures[i:i + BATCH] for i in range(0, len(pictures), BATCH)]
    with cf.ThreadPoolExecutor(4) as pool:
        looks = [[pool.submit(quality, b, f'{seat}-{n}') for seat in (1, 2)] for n, b in enumerate(batches)]
        facts = [[pool.submit(product, b, text, refs, f'p{seat}-{n}') for seat in (1, 2)] for n, b in enumerate(batches)] if text else []
        looks = [[f.result() for f in pair] for pair in looks]
        facts = [[f.result() for f in pair] for pair in facts]
    rows = {}
    for n, batch in enumerate(batches):
        for p in batch:
            seats = [seat[p] for seat in looks[n]]
            errors = [seat[p] for seat in facts[n]] if facts else []
            wrong = [e['wrong'] or '未写明' for e in errors if e['verdict'] == '错']
            # 取两席中较低的一档。“可用”只说明没有明显毛病，也拦下。
            level = min((s['level'] for s in seats), key=LEVELS.index)
            rows[p] = dict(blocked=level != LEVELS[-1] or bool(wrong), level=level, seats=seats,
                           product_checked=bool(text), product_wrong=wrong,
                           product_unclear=[e['unclear'] for e in errors if e['unclear']])
    return dict(schema='E1_VISUAL_GATE_1', model=MODEL, pictures=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('out', type=Path)
    parser.add_argument('pictures', nargs='+', type=Path)
    parser.add_argument('--product', type=Path)
    parser.add_argument('--ref', nargs='+', type=Path, default=[])
    a = parser.parse_args()
    if bool(a.product) != bool(a.ref):
        raise SystemExit('--product 和 --ref 要同时给')
    for f in [*a.pictures, *a.ref, *([a.product] if a.product else [])]:
        if not f.is_file():
            raise SystemExit(f'找不到文件：{f}')
    if a.product and not judge.readable(a.product.read_bytes()):
        raise SystemExit(f'商品说明是空的：{a.product}')
    text = a.product.read_text(encoding='utf-8') if a.product else None
    if len({p.resolve() for p in a.pictures}) != len(a.pictures):
        raise SystemExit('有重复的图片')
    if a.out.exists():
        raise SystemExit(f'{a.out} 已存在，请换一个新目录')
    try:
        result = gate(a.pictures, text, a.ref)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f'没有得出结论：{error}')
    a.out.mkdir(parents=True)
    (a.out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for p, r in result['pictures'].items():
        print(f"{'拦下' if r['blocked'] else '没拦下'}  {Path(p).name}  水准：{r['level']}  差距：{r['seats'][0]['gap']}")
        if r['product_wrong']:
            print(f"      商品画错：{'；'.join(r['product_wrong'])}")
        if r['product_unclear'] and not r['blocked']:
            print(f"      商品看不清、需自己核对：{'；'.join(r['product_unclear'])}")


if __name__ == '__main__':
    main()
