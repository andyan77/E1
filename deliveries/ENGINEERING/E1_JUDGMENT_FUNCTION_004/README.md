# E1 专业判断函数 004

`J(x,c) = M(x,c | K,R)`：给它一项任务、完整的作品和情境，它按自己的专业内核判断，自己决定要不要读 KE、读哪些、怎样用，交出一份自由文本的专业判断。

**状态：完整函数候选，在 [003](../E1_JUDGMENT_FUNCTION_003/README.md) 上定向修改。** 新认识和修复效果都未验证。003 的 S2、S3 为 FAIL，本版没有验收，正式状态不变；尚未登记为 main 的运行模块，合并前要先登记。

| 模块 | 文件 | 内容 |
|---|---|---|
| K | [KERNEL.md](KERNEL.md)、[PROVENANCE.md](PROVENANCE.md) | 判断内核原文；相对 003 的增删、依据、边界和未解决的问题 |
| R | [KE.md](KE.md)、`judge.py e1` | 怎样发现疑问、取知识、拒用、留痕；以后验收怎样呈现外部事实 |
| E1 | [judge.py](judge.py) | 唯一调用入口和全部对照条件 |
| 证据 | [VALIDATION.md](VALIDATION.md)、[examples/](examples/README.md)、[receipt.json](receipt.json) | 实际运行、已知弱点、未验证项 |

## 调用

需要 Linux、`bwrap`、已登录的 Codex CLI、Python 3.10 以上；有图片时另需 Pillow。KE 目录的准备命令在 [KE.md](KE.md)。

```bash
export E1_PRIVATE_TREE=/绝对路径/要对模型隐藏的目录 E1_KE_HOME=/绝对路径/ke-b043
```

```bash
python3 -B judge.py e1 examples/request.json --out /仓库外/新目录
```

若 `~/.codex/sessions` 是软链接，再把 `E1_SESSION_STORE` 设成它的真实路径。可用 `--model`、`--effort`、`--timeout` 指定运行条件，默认 `gpt-6.2-sol`、`high`、每步 900 秒。默认不留会话；`--retain-session` 用于获准的核证。

**输入**是一个 `E1_J_INPUT_1` JSON：`c` 写任务和情境，`x` 写判断对象，两者都用普通的话或自由结构；`materials` 逐件列出作品（`id`、`path`，可加 `stage`、`viewing_conditions`、`version`、`source`、`sha256`）。支持 UTF-8 文本和 PNG/JPEG/WebP。不用给知识编号，也不用选料。音频、视频目前只能给如实标明的替代视图，不能冒充完整作品。

**输出**：`answer.md` 是判断；`record.json` 是知识决定、依据、影响和版本；`1-judge/` 到 `4-revise/` 是每步的实际输入、事件和原始答复。任务、作品和 K 只在开头读一次，后面每步都用这一份，运行中改动原文件不会混进来；`supply-N/` 是当次实际读到的知识。输出目录只给本人访问权限。

调用方要读 `knowledge.status`。没有 KE 或接口失败时，函数仍交出仅凭 K 的判断，退出码为 0，状态写明 `UNAVAILABLE` 或 `CALL_FAILED`，不能当作“它决定不用知识”。第一步判断本身失败时没有答案，退出码为 2。

## 对照条件

| 条件 | 命令 | 模型得到什么 |
|---|---|---|
| 强原生 | `prepare --arm A`，`run` | 任务、作品 |
| 仅固定 R | `--arm B` | A 加 `resources` 里冻结的知识 |
| 仅 K | `--arm C` | A 加 K |
| K 加固定 R | `--arm D` | C 加与 B 相同的知识 |
| 历史内核 | `--arm DEV01` | A 加 DEV-0.1 内核 |
| **K 加自主 R** | `e1` | C，再自主取用或拒用 |
| 原生加自主 R | `e1 --no-kernel` | A，再自主取用或拒用 |

```bash
python3 -B judge.py prepare request.json --arm D --out /仓库外/新目录
```

```bash
python3 -B judge.py run /仓库外/新目录
```

各条件的任务、作品和身份说明逐字节相同，K 只在指令里，知识只在输入里。`e1` 的第一步与 C（或 A）完全一样，所以同一次运行里就有“取知识前”和“取知识后”两份答卷。`e1` 会多调用模型 1 到 4 次（失败时每步重试一次），比较时要把这份额外的思考机会算进去。

## 适用边界

- 适合有实物或完整原型、需要比较、诊断、取舍或改进的作品判断。它不打分；需要 C2 分数记录的消费者按现行接口另行提供。
- 003 实测过静态图像和短文字；004 只用示例短文字实跑过一次。长文、多图系列、影音、空间实景没有实测。
- 难分高下的作品，同一输入两次运行可能选不同的一件（见 [003 的验证记录](../E1_JUDGMENT_FUNCTION_003/VALIDATION.md)）。要用作定论时应多次独立运行。
- 模型只看到所给材料和取来的知识，不联网、不核实事实；答卷里的外部事实要由使用者按所写来源核对。模型身份只有请求值，没有独立核证。
- KE 原文、私有作品和运行目录都放在仓库外。
