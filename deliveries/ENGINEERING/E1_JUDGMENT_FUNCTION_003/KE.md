# R：E1 怎样消费 KE

E1 不建知识库，也不另做检索。它在自己的判断里发现缺口，调用 KE 已登记的消费接口读原文和关系，再决定用不用。实现在 [judge.py](judge.py) 的 `e1` 命令。

## 一次消费怎样发生

| 步 | 模型看到什么 | 交出什么 |
|---|---|---|
| 1 判断 | 任务、作品、K。与“仅 K”条件逐字节相同 | 完整判断 |
| 2 要不要知识 | 加上自己的判断和 KE 目录 967 个标题 | 不取、没有对得上的，或至多三处疑问：哪里定不下来、读到什么会改变判断、想读哪几篇、要找的关系 |
| 3 拿知识问作品 | 所选原文、按疑问从正文检索到的原文、它们之间的关系、通向别处的关系 | 作品上的新发现（落点、依据、条件是否具备、改哪一句、动选择还是理由还是修法），以及不用哪几篇、为什么。需要时可沿关系再读一次 |
| 4 改判断 | 自己的判断和发现，**看不到知识原文** | 改后的完整判断，留用和丢弃了哪些发现 |

不取、没有对得上、读后不用时，交付的就是第 1 步原稿，一个字不动。

**为什么先判断后取知识。** 以前把知识和作品一起交给模型，每案都取，多出的认识属实，却把大理由挤薄，有一案因此改选（见 [PROVENANCE.md](PROVENANCE.md)）。现在知识只能经过“作品上看得到的发现”进入判断，并且只改到它该改的那一层。

**为什么不只看标题。** 标题只用来想起可能有什么。第 2 步写下的疑问会交给 KE 的 `activate` 在全文里找，至多补四篇；关系可以带到目录里没想到的另一篇。取回的都要按原文的条件再筛。

## 结果状态

`record.json` 的 `knowledge.status`：

| 状态 | 含义 | 交付 |
|---|---|---|
| `DECLINED` | 模型判断不需要 | 第 1 步原稿 |
| `NO_MATCH` | 有缺口，目录里没有对得上的 | 第 1 步原稿 |
| `READ_NOT_USED` | 读了，没有发现能留用 | 第 1 步原稿 |
| `USED` | 至少一处发现改了判断 | 改后的判断 |
| `UNAVAILABLE` | 本机没有获准的 KE 版本，或摘要不符 | 第 1 步原稿，写明原因 |
| `CALL_FAILED` | 接口或某一步模型调用失败，重试一次仍不行 | 第 1 步原稿，写明原因 |

后两种不是拒用，不能计入合理拒用。`USED` 只说明判断被改了，改得好不好要另行评审。

记录里还有：疑问、目录选中的和全文找到的编号、编造的编号、供给摘要和字节数、每条发现的依据与改动、没有依据而剔除的发现、不用的原文和理由、选择是否改变、每步用时和用量。

## 版本与接口

| 项 | 身份 |
|---|---|
| 知识源 | KE B043，`knowledge-engineering@4d6bbe37`，`source.zip` SHA-256 `ce0b05d6…` |
| 消费接口 | `af610c05` 的 `tools/mcdm-use/ke_consume.py`，KE 自 2026-12-15 起登记的生产版本 |
| 用到的命令 | `catalog`、`activate`、`consume`、`relations` |

完整摘要钉在 `judge.py` 的 `KE_FILES`，不符就不取。知识版本更新时改这张表并重新验证，K 不用动。

- 原文经 KE-CONSUME-2 的 `consume` 取得，完整、不截断，连同 KE 规定的必要语境。
- 关系取自同一版本已发布的语义关系。2,953 条里只有 123 条另有逐条复核证据；其余是 KE 的编辑综合，按可被作品推翻的看法使用。
- 不加载 KE 的联读研究档和创作者角色。

准备接口目录（在有权限的机器上，`$KE` 是 knowledge-engineering 的克隆，`$E1_KE_HOME` 是仓库外的新目录）：

```bash
mkdir -p "$E1_KE_HOME" && git -C "$KE" archive af610c0537db138bfdd390451b7a74fd6e76b9e3 tools/mcdm-use | tar x -C "$E1_KE_HOME" && for f in source.zip roles.zip; do git -C "$KE" show 4d6bbe37fb33e1a1ea36fdcb0a374e2d67c4c198:r05/delivery/$f > "$E1_KE_HOME/$f"; done && git -C "$KE" show 4d6bbe37fb33e1a1ea36fdcb0a374e2d67c4c198:r05/delivery/evidence/ke-v21-foundation-candidate/reviewed-relations-v2.1.json > "$E1_KE_HOME/reviewed-relations.json"
```

## 固定供给对照

每次取用都把实际供给冻结在 `supply-N/`：`texts.md`、`relations.md` 和带摘要的 `resources.json`。把 `resources.json` 的内容放进请求的 `resources`，B、D 两臂就能读到同一批知识。自主路径和固定供给是两种条件，分开记，不能互相代替。

知识原文属私有材料，运行目录放在仓库外。
