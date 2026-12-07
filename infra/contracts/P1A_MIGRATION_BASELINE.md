# P1a 迁移基线与状态映射

依据：E1 剩余步骤实施计划 v0.3（Codex 复核 PASS，计划 SHA `63ea2527…a234`）第 6 节 P1a。
施工：Claude Code（claude-opus-5-5）。本文件只固定基线与映射规则，**不推进正式状态**（状态推进在 P1d，须用户授权登记）。

## 1 两侧基线（回读时间 2026-12-05T19:38:38Z）

| 对象 | 固定值 |
|---|---|
| Drive 正式主仓 ZIP | 修订 24 / D031；SHA-256 `fc037c99a4cf93ba10a6a3aaf78508ddb3152ea9fe9969733e9e9b43780ada7a`；verify_handoff PASS，3575 文件 |
| Drive 正式状态 `03_STATE.json` | SHA-256 `545c221fcd06b9b6b0b30307e25305dcfd36085156ce362fe21070eb48a7be81` |
| GitHub `andyan77/E1` | public；`main=5f9f340087162b29df4c543f3c5df6d81c4d8570`；工作树干净 |
| 工程投影 | `infra/state_projection.json`：修订 24、D031、authority `CTRL-E1-003`、publisher `DRIVE_CTRL-E1-003`、`formal_cutover_authorized=false` |
| main 分支保护 | 强制 PR；必需检查 `E1 Engineering Gate`、`E1 Trusted Regression`（strict）；管理员受约束；禁止强推/删除；需解决审查对话；批准人数 0 |
| 标签规则集 `E1 controlled formal tags`（id 28740793） | active；`refs/tags/e1-v*`、`refs/tags/e1-probe/*` 禁止创建/更新/删除；`bypass_actors=[]` |
| Actions Secrets / Variables | 均为空（此前临时资产与授权载体已清除） |
| 账户能力 | GitHub Free：私有仓库无法启用分支保护（`E1-migration-evidence` 查询保护返回 HTTP 403 "Upgrade to GitHub Pro or make this repository public"） |
| 私有证据仓 `andyan77/E1-migration-evidence` | private，95 个条目，无分支保护 |

## 2 状态结构对照

- 顶层字段两侧一致；差异仅为 3 个定位字段（`repository_url`、`command_document_url`、`collaboration_folder_url`），工程投影已替换为 `[access-controlled archive locator]`。
- `decisions` 31 条完全一致；`evidence_results` 26 条中 2 条有差异（P1b 逐条核对）。
- 任务字段：工程投影删去了 36 个任务级字段（W1 4、C1 1、W2 11、C2 4、W3 13、W4/M1/R1 各 1）。这些字段主要引用 `deliveries/` 路径，另有 W2 `independent_review` 字段含 2 个 Google 定位地址（P1b 已替换为不透明 `asset:E1-LOC-*`，地址入私有索引）；状态共引用 61 个交付路径，其中只有少数存在于公开仓库，其余仅在 Drive 主仓 ZIP 内。

## 3 映射规则

| 信息 | 去向 |
|---|---|
| 任务状态、依赖、决定、证据结论、版本 | 公开状态 `03_STATE.json`（恢复 36 个任务级字段，不再只保留 6 个基础字段；含盲评结构的值按下表"不公开"行处理） |
| 指向公开仓库内文件的路径 | 原样保留 |
| 指向仅存于 Drive 主仓 ZIP 内文件的路径 | 改写为稳定资产引用 `asset:E1-REV24-MAIN#<原路径>`，路径本身不变；资产 `E1-REV24-MAIN` 的摘要即上表 ZIP SHA-256 |
| 修订 24 之后的 Drive 交付包（W3-1、W3-4A/4B、W3-R1/R2、W3-ARCH-2/3/4、INFRA-CODEX-01、D032 准备等） | 每个包一个资产 ID（`asset:<ID>`）+ SHA-256 + 处置阶段，进入公开状态 |
| 资产 ID → 实际地址（Drive 链接、本地工作目录） | 私有索引（Drive 私有文件或 `E1-migration-evidence`），不进公开 Git |
| 盲评参考、匿名映射、未揭盲原答、协调材料 | 不进任何 Git，只以资产 ID + 摘要出现 |
| 恢复字段中被公开门禁（G1 `REFERENCE_MARKER`）判为盲评或私有结构化数据的值（如 W3 `review_dispatch` 的封存轮次结构） | 不公开；写为 `{withheld, asset_ref: asset:E1-REV24-MAIN#03_STATE.json, json_pointer, sha256}`，原值保留在冻结的修订 24 原件中 |
| 3 个顶层定位字段 | 公开状态写 `asset:` 引用；地址入私有索引 |

规则的好处：不需要逐个判断 3565 个历史文件能否公开；Drive 修订 24 主仓作为一个整体资产冻结，原路径保持可追溯。

## 4 对 D2（公开或私有）的事实输入

- 账户为 GitHub Free。改为私有会失去分支保护与必需检查，等于取消用户要求保持的远程门禁。
- 可执行选项：
  - A 保持公开（零成本，门禁保持），私有资料按第 3 节进入私有索引。**建议。**
  - B 升级 GitHub Pro 后改私有（需付费，门禁可保留）。
- 未作决定前保持现状（公开）。

## 5 下一步（P1b）

按第 3 节规则整理：恢复 36 个任务级字段的映射草稿；为修订 24 之后每个交付包分配资产 ID 并对照 Codex 本地工作目录与 Drive 核对摘要；形成私有索引草稿。P1b 不修改正式状态。
