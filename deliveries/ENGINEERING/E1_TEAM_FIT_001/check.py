#!/usr/bin/env python3
"""把作品里能互相核对的地方列成清单，逐处配上原图裁图，供人核对。自测没有过关，见 ROUNDS.md。

用法: check.py 委托.txt 新目录 图片 ... [说明.txt ...]   图片为 PNG/JPEG/WebP，至少一张；说明为 UTF-8 文本
两步：先找出能互相对照的地方（同一样东西的几次出现、图和写着它的字、标出的数和画出的形、两种语言），
程序按位置从原图裁出，缩放到差不多大小并排；再连同原图看清一遍，逐张写下读到什么。
写入新目录：对账.md 是清单，每条配裁图，末尾写明每一处的去向；record.json 是记录，含没核成和没用上的；裁图/；1-找/ 与 2-看清/ 是两次调用的完整记录。
带旋转信息、透明底或 WebP 的图，会先转正、垫浅灰底，另存到 图/，之后都用这一份；动图只取第一帧。
E1_PRIVATE_TREE 等环境变量同 e1.py，不需要团队口径。新目录请放在仓库外。
每一条都要人对着原图核过再用；写着“没有”“未见”的，回整张图找一遍。它不是评价，也不说哪件更好；没有列出的不等于没有问题。
"""
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge

MOST, TOP, SIDES, TILE = 10, 5, 4, (800, 700)   # 最多核对几处、清单最多列几条、每处最多几边、每格大小
CLEAR = ('对不上', '对得上')
NONE = ('', '无', '没有', '留空', '无影响')
FIND = '''这一步只找，不评价，也不选。把全部作品和文字从头看完，找出作品里能互相核对的地方：
- 同一样东西出现两次以上：同一个人、同一件衣物或商品、同一处部件、同一个字或标志、同一段内容的两种语言。
- 图和写着它的字：字里说的，图上是不是真这样。必要事实里的说法也要核。
- 标出的数和画出的形：长短、比例、合计对不对得上。
每一处写清几次出现各在哪张图的什么位置、看到了什么。先不下结论，拿不准的正是要放大看的。最值得放大核对的排在前面，最多 10 处，没有就留空。
只返回一个 JSON 对象，不加代码围栏：{"pairs":[{"what":"同一样什么","sides":[{"image":"甲-01","box":[左,上,右,下],"seen":"看到了什么"}],"doubt":"放大后要看清什么"}]}。
sides 每处 2 到 4 个。image 写图名；box 是那一处占整张图宽高的百分比，0 到 100，框住它，四周稍留一点。说法来自文字材料的，image 写材料名，box 留空，seen 照抄原文。'''
LOOK = '''附件里是先前列出的核对处，和有关的原图。程序已按位置从原图裁出、放大，每处一张图，图名是编号，从左到右、从上到下对应列出的先后；来自文字的没有图。
逐处看清再定：
- 裁到的不是说的那样东西，status 写 裁偏，不要猜。看不清写 看不清。
- reads 逐张写，每张一句：这张图上这一处读到什么字、什么形状、几个、多长。各写各的，不合起来概括，不推测原因。文字来源照抄。先回原图看它在整张里的位置，同一张图别处有补充或相反的，也写进这一句。
- same 定这几次出现是 同一件、同一款、同一类 还是 不同；status 定它们对不对得上。角度、远近、光线、修图、可以拆换的部件能解释的差别，不算对不上。
- matters 从严：只有这些读数会推翻必要事实或任务里的一个说法、一个多数人看第一眼就会有的印象，或者改掉一条具体建议，才写，写明是哪一个。只是确认没有矛盾的、细小的对齐和取整、示意图里的占位内容、自己起疑又自己打消的，一律留空。全部加起来最多写 4 处，没有就都留空。
只返回一个 JSON 对象，不加代码围栏：{"facts":[{"n":1,"status":"对不上、对得上、裁偏 或 看不清","same":"同一件、同一款、同一类 或 不同","reads":[{"image":"甲-01","read":"40 字内"}],"matters":"60 字内"}]}。每处都要有一条。'''


def plain(path):
    """不用处理就能直接用的图，返回媒体类型；要先转存的返回 None；打不开的当场退出。"""
    try:
        with Image.open(path) as image:
            image.load()
            ready = (image.format in ('PNG', 'JPEG') and image.getexif().get(274, 1) == 1
                     and 'A' not in image.mode and 'transparency' not in image.info)
            return f'image/{image.format.lower()}' if ready else None
    except (OSError, SyntaxError, ValueError):
        raise SystemExit(f'图片打不开：{path}')


def upright(path, target):
    """转正，垫浅灰底，存成 PNG。"""
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert('RGBA')
    base = Image.new('RGBA', image.size, (236, 236, 236, 255))
    base.alpha_composite(image)
    target.parent.mkdir(exist_ok=True)
    base.convert('RGB').save(target)
    return target


def tile(path, box):
    """把一次出现从原图裁出并放大，四周多留 15%。位置无效返回 None。"""
    try:
        x0, y0, x1, y1 = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if not (min(x1, 100) - max(x0, 0) >= .5 and min(y1, 100) - max(y0, 0) >= .5):
        return None
    dx, dy = max(2, (x1 - x0) * .15), max(2, (y1 - y0) * .15)
    with Image.open(path) as opened:
        image = opened.convert('RGB')
    w, h = image.size
    part = image.crop((round(max(0, x0 - dx) * w / 100), round(max(0, y0 - dy) * h / 100),
                       round(min(100, x1 + dx) * w / 100), round(min(100, y1 + dy) * h / 100)))
    if 0 in part.size:
        return None
    k = min(TILE[0] / part.width, TILE[1] / part.height)
    return part.resize((max(1, round(part.width * k)), max(1, round(part.height * k))), Image.LANCZOS)


def lay(tiles, path):
    """每行两张，从左到右、从上到下。"""
    rows = [tiles[i:i + 2] for i in range(0, len(tiles), 2)]
    sheet = Image.new('RGB', (max(sum(t.width for t in r) + 24 * (len(r) - 1) for r in rows),
                              sum(max(t.height for t in r) for r in rows) + 24 * (len(rows) - 1)), 'white')
    y = 0
    for row in rows:
        x = 0
        for t in row:
            sheet.paste(t, (x, y))
            x += t.width + 24
        y += max(t.height for t in row) + 24
    path.parent.mkdir(exist_ok=True)
    sheet.save(path, quality=93)


def call(out, instruction, materials, key):
    request = out.with_name(out.name + '.request.json')
    judge.write_json(request, dict(schema='E1_J_INPUT_1', x='所附匿名作品与说明', c=instruction, materials=materials))
    judge.prepare(request, out, 'A')
    if judge.run(out, timeout=900, effort='high', retain_session=True)['transport_result'] != 'PASS':
        raise SystemExit(f'调用未完成，见 {out}/run.json')
    reply = (out / 'answer.md').read_text(encoding='utf-8')
    try:
        rows = json.loads(reply.strip().removeprefix('```json').removeprefix('```').removesuffix('```'),
                          parse_constant=str)[key]   # NaN 之类留作文字，按位置无效处理
        if not isinstance(rows, list):
            raise TypeError(f'{key} 应是一个列表')
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(f'答复读不出来，没有出清单：{error}')
    return rows


def cut(found, images, out):
    """图名和位置都有效的一边配裁图；不是图名、没有位置、写了原话的一边当作文字来源。
    至少两边、其中至少一张裁图，才留下。返回 (留下的, 没有核的)。"""
    kept, dropped = [], []
    for pair in found:
        sides, unused = [], []
        rows = pair.get('sides') if isinstance(pair, dict) else None
        for row in rows if isinstance(rows, list) else []:
            side = row if isinstance(row, dict) else {}
            name, box, seen = str(side.get('image') or ''), side.get('box'), str(side.get('seen') or '')
            if name not in images and Path(name).stem in images:   # 模型有时连扩展名一起写
                name = Path(name).stem
            shot = tile(images[name], box) if name in images else None
            if len(sides) < SIDES and (shot or name not in images and not box and seen):
                sides.append((dict(image=name, box=box, seen=seen), shot))
            else:
                unused.append(row)
        shots = [shot for _, shot in sides if shot]
        if len(kept) == MOST or len(sides) < 2 or not shots:
            dropped.append(pair)
            continue
        n = len(kept) + 1
        lay(shots, out / '裁图' / f'{n:02d}.jpg')
        kept.append(dict(n=n, what=str(pair.get('what', '')), doubt=str(pair.get('doubt', '')), sides=[side for side, _ in sides], unused=unused))
    return kept, dropped


def settle(rows, pairs):
    """把第二步的答复对回每一处。没有答到、没有读数的照实记下。"""
    answered = {}
    for row in rows:
        number = re.search(r'\d+', str(row.get('n'))) if isinstance(row, dict) else None
        if number:
            answered.setdefault(int(number.group()), row)
    facts = []
    for p in pairs:
        row = answered.get(p['n'], {})
        reads = [r if isinstance(r, dict) else dict(read=r) for r in row.get('reads') or []] if isinstance(row.get('reads'), list) else []
        reads = [dict(image=str(r.get('image') or ''), read=str(r['read'])) for r in reads if r.get('read')]
        status = next((s for s in ('裁偏', '看不清', *CLEAR) if s in str(row.get('status'))), '没有答到')
        matters = str(row.get('matters') or '').strip()
        facts.append(dict(n=p['n'], what=p['what'], status=status if reads or status not in CLEAR else '没有读数', same=str(row.get('same', '')),
                          reads=reads, matters='' if matters.strip('。. ') in NONE else matters))
    return facts


def report(facts, dropped):
    clear = [f for f in facts if f['status'] in CLEAR]
    matter = [f for f in clear if f['matters']]
    listed = matter[:TOP]
    parts = ['# 对账清单\n每条都请对着原图核过再用；写着“没有”“未见”的，回整张图找一遍。没有列出的不等于没有问题。']
    for f in listed:
        parts.append(f"## {f['what']}\n{f['status']}，{f['same']}。\n" + '\n'.join(f"- {r['image']}：{r['read']}" for r in f['reads'])
                     + f"\n\n可能的影响（推断）：{f['matters']}\n\n![{f['what']}](裁图/{f['n']:02d}.jpg)")
    if not listed:
        parts.append('看清的地方里，没有找到会影响判断的。' if clear else '这次没有一处核成，不能说明没有问题。' if facts or dropped
                     else '没有找出能互相核对的地方，不能说明没有问题。')
    counts = [('列在上面', len(listed)), (f'可能有影响、超出 {TOP} 条没有列出', len(matter) - len(listed)), ('看清了、不影响判断', len(clear) - len(matter)),
              ('裁偏或看不清', sum(f['status'] in ('裁偏', '看不清') for f in facts)), ('第二步没有答到或没有读数', sum(f['status'].startswith('没有') for f in facts)),
              (f'位置或来源无效，或超出 {MOST} 处，没有核', len(dropped))]
    parts.append(f'共找出 {len(facts) + len(dropped)} 处：' + '；'.join(f'{name} {n} 处' for name, n in counts if n) + '。详见 record.json。' if facts or dropped else '共找出 0 处。')
    return '\n\n'.join(parts) + '\n', [f['n'] for f in listed]


def check(brief, out, files):
    out, files = Path(out), [Path(f) for f in files]
    if out.exists():
        raise SystemExit(f'{out} 已存在，请换一个新目录')
    for f in (Path(brief), *files):
        if not f.is_file():
            raise SystemExit(f'找不到文件：{f}')
        if not judge.readable(f.read_bytes()):
            raise SystemExit(f'文件是空的：{f}')
    if len({f.stem for f in files} | {'任务', '核对处'}) != len(files) + 2:
        raise SystemExit('文件名（不含扩展名）不能重复，也不能叫“任务”或“核对处”')
    images = {f.stem: f for f in files if f.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp')}
    if not images:
        raise SystemExit('对账要从原图裁图，至少给一张图片')
    media = {name: plain(f) for name, f in images.items()}
    texts = [dict(id=f.stem, path=str(f.resolve()), media_type='text/plain') for f in files if f.stem not in images]
    out.mkdir(parents=True)
    images = {name: f if media[name] else upright(f, out / '图' / f'{name}.png') for name, f in images.items()}
    pictures = [dict(id=name, path=str(f.resolve()), media_type=media[name] or 'image/png') for name, f in images.items()]
    task = Path(brief).read_text(encoding='utf-8').strip()
    found = call(out / '1-找', task + '\n\n' + FIND, texts + pictures, 'pairs')
    pairs, dropped = cut(found, images, out)
    facts = []
    if pairs:
        listing = out / '核对处.txt'
        listing.write_text('\n'.join(f"{p['n']:02d}　{p['what']}\n" + '\n'.join(f"  - {s['image']}：{s['seen']}" for s in p['sides'])
                                     + f"\n  要看清：{p['doubt']}" for p in pairs), encoding='utf-8')
        mark = '核对处' if any(name.isdigit() for name in images) else ''   # 原图本身用数字命名时，裁图名加前缀以免重名
        shots = [dict(id=f"{mark}{p['n']:02d}", path=str((out / '裁图' / f"{p['n']:02d}.jpg").resolve())) for p in pairs]
        used = {s['image'] for p in pairs for s in p['sides']}
        facts = settle(call(out / '2-看清', LOOK, [dict(id='核对处', path=str(listing.resolve()), media_type='text/plain')] + shots
                            + [p for p in pictures if p['id'] in used], 'facts'), pairs)
    text, listed = report(facts, dropped)
    judge.write_json(out / 'record.json', dict(pairs=pairs, facts=facts, dropped=dropped, listed=listed))
    (out / '对账.md').write_text(text, encoding='utf-8')
    return text


if __name__ == '__main__':
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    print(check(sys.argv[1], sys.argv[2], sys.argv[3:]))
