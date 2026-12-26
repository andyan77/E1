"""比较几篇小红书穿搭类笔记的标题：哪篇更可能被点开。

适合：在内容不同的几篇笔记之间选。
不适合：在同一篇的几种写法里挑。标题越相近越接近瞎猜，遇到相近的会直接说明，不下结论。
只看标题文字，不调用模型，不联网。权重学自 Qilin 数据集（清华大学与小红书公开发布）里的真实展示与点击。
用法：python3 -B title.py 标题一 标题二 [标题三 ...]      或   python3 -B title.py --file 标题.txt（一行一个）
"""
import json, math, re, sys
from collections import Counter
from pathlib import Path

SURE = 0.75   # 低于这个把握不下结论
SHORT = 4     # 学习材料里没有更短的标题
ALIKE = 0.15  # 二字词重合到这个程度，把握就不准了
KNOWN = 0.5   # 认得的字不到一半就不排
SCOPE = ("把握是在内容不同、点击率相差 1.5 倍以上的笔记之间考出来的；差距更小时接近瞎猜。学习材料以秋冬穿搭为主。\n"
         "只预测会不会被点开，不判断标题好坏、是否属实或合规；改了标题不保证点击会涨。不要按分数反复改标题，堆热词也能得高分。")


def load(path=Path(__file__).with_name("title_weights.json")):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["w"], data["idf"]


def score(title, model):
    weights, idf = model
    text = re.sub(r"\s\s+", " ", title.lower())
    grams = Counter(text[i:i + n] for n in (1, 2, 3) for i in range(len(text) - n + 1))
    parts = {g: (1 + math.log(c)) * idf[g] for g, c in grams.items() if g in idf}
    norm = math.sqrt(sum(v * v for v in parts.values()))
    return sum(v * weights.get(g, 0.0) for g, v in parts.items()) / norm if norm else 0.0


def chance(a, b, model):
    """标题 a 比 b 点击率更高的把握。"""
    return 1 / (1 + math.exp(score(b, model) - score(a, model)))


def alike(a, b):
    a, b = ({t[i:i + 2] for i in range(len(t) - 1)} for t in (a.lower(), b.lower()))
    return len(a & b) / len(a | b) >= ALIKE if a | b else True


def unusable(title, model):
    if len(title) < SHORT:
        return f"不足 {SHORT} 个字，没学过这么短的标题"
    chars = [c for c in title.lower() if not c.isspace()]
    if sum(c in model[1] for c in chars) < KNOWN * len(chars):
        return "认得的字不到一半"
    return ""


def rank(titles, model):
    return sorted(titles, key=lambda t: (-score(t, model), t))


def compare(a, b, model):
    if alike(a, b):
        return "两条太相近，不下结论"
    sure = chance(a, b, model)
    shown = f"{math.floor(sure * 100)}%"
    return f"把握 {shown}" if sure >= SURE else f"拿不准（{shown}）"


def read(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        sys.exit(f"读不了 {path}：{'不是 UTF-8 文本' if isinstance(error, UnicodeDecodeError) else error.strerror}")


def main(args):
    if "--file" in args:
        args = read(args[1]) if args[0] == "--file" and len(args) == 2 else []
    titles = list(dict.fromkeys(t.strip() for t in args if t.strip()))
    if not titles or titles[0].startswith("--"):
        sys.exit(__doc__)
    model = load()
    for title in list(titles):
        if reason := unusable(title, model):
            print(f"没有排：{title}（{reason}）")
            titles.remove(title)
    if len(titles) < 2:
        sys.exit("可以比较的标题不足两个。")
    order = rank(titles, model)
    print("更可能被点开的在前：")
    for i, title in enumerate(order):
        print(f"{i + 1}. {title}" + (f"    对下一条：{compare(title, order[i + 1], model)}" if i + 1 < len(order) else ""))
    if len(order) > 2:
        print(f"第一条对最后一条：{compare(order[0], order[-1], model)}")
    print(SCOPE)


if __name__ == "__main__":
    main(sys.argv[1:])
