# D032 用户所有者切换决定（P1d）

依据：实施计划 v0.3 第 4 节、第 6 节 P1d；P1a/P1b 登记材料；P1c 兼容验证器（main `a98996f`）及其授权提交绑定补充。
施工：Claude Code（claude-opus-5-5）。独立审查：Codex。本文件是人可读的决定记录；状态推进的授权依据是候选之外独立登记的 `E1_STATE_AUTHORIZATION`（V2），不是本文件。

## 1 用户指示（原话）

| 时间（UTC） | 原话 |
|---|---|
| 2026-12-05T18:27:14Z | 之前的指挥中枢协作协议需要取消，改为本地Claude code双agent协作，知识深研由WEB GPT 6 pro执行；远程的契约门禁需要保持，但避免过重过于繁琐的交接流程 |
| 2026-12-07T13:24:54Z | 开始 P1d 切换 |

## 2 决定内容

1. 取消指挥中枢协作协议。项目由用户直接持有（`E1_USER_OWNER`），GitHub `andyan77/E1` 受保护 main 成为唯一正式状态源（publisher `GITHUB_MAIN`）。
2. 正式状态从修订 24（D031，CTRL-E1-003，Drive）推进到修订 25（D032）。本次只换权威与登记，不改变任何任务状态、依赖、已验收交付、决定历史或证据历史；W3 仍为 REVISION，`next_tasks` 仍为 W3。
3. 恢复工程投影删去的 36 个任务级历史字段，取值与 P1b 草稿（`infra/contracts/p1b_task_field_draft.json`）逐项一致，并受 P1c 锁定摘要约束。W3 `review_dispatch` 含盲评结构，只公开修订 24 原件指针与原值摘要。
4. 3 个顶层定位字段（`repository_url`、`command_document_url`、`collaboration_folder_url`）写为不透明资产引用 `asset:E1-LOC-*`，实际地址由私有索引承接（P1a 第 3 节）。
5. 资产台账 `infra/contracts/p1b_asset_registry.json` 共 55 项，逐项填写 `formal_status`：
   - `FORMAL_BASELINE_REV24` 1 项：修订 24 正式主仓 `E1-REV24-MAIN`；
   - `IN_REV24_FORMAL_RECORD` 3 项：修订 24 正式记录已按摘要引用并处置（W3-CODEX-01-STAGE1 由 D031 验收；W3-D031-FROZEN-DISPATCH；W3-D030-PROFESSIONAL-REVIEW）；
   - `NOT_IN_FORMAL_STATE` 51 项：50 项为修订 24 之后的提交或工作处置，另 1 项为修订 24 正式记录未引用的 D030 私有检查点；均未获正式处置。原提交状态与工作处置照原样保留，不升级；W3-4B 两项 FAIL、R2 有界失败关闭、ARCH-3 `BLOCKED`、ARCH-4 `NOT_RUN` 均保留。
   修订 25 追加一条证据记录，绑定台账与恢复草稿的 SHA-256。
6. CTRL-E1-004（用户授权工作中枢、非正式发布）作出的处置**本次不追认**，其中包括它准备的"D032/修订 25 结案登记候选"（台账 `W3-D032-REGISTRATION-PREP`）。该候选未被采用；本决定是正式 D032，编号与其无关。W3 的去向由用户在 P3（ARCH-4 审查与 GPT 6 Pro 意见）之后以 D1 决定。
7. 修订 24 中两条证据记录（第 1、5 条）的附加字段 `next_task`、`domain_effectiveness` 未写回公开状态：历史证据须保持不变前缀。原值保存在修订 24 原件中，公开值见 P1b 草稿 `restored_evidence_fields`。

## 3 路径解析规则

状态中的历史路径保持原值（已验收提交、决定来源与证据来源受不变约束）。

1. 历史路径（裸 `deliveries/…` 与 `asset:E1-REV24-MAIN#<路径>`）的权威字节是冻结资产 `E1-REV24-MAIN`（Drive 修订 24 主仓 ZIP，SHA-256 `fc037c99…ada7a`）内同一相对路径的文件。
2. 公开仓库中的同路径文件只在与冻结原件逐字节一致时可替代使用。P1d 核对时状态引用的 55 个路径中有 7 个存在公开副本，5 个一致；`deliveries/C2/C2_CODEX_ENGINEER_001/archive_reference.json` 与 `deliveries/W2/W2_FINAL_ACCEPTANCE/frozen_spec_index.json` 的公开版去除了原件定位，不能替代原件。
3. 其他 `asset:<ID>`（含 `asset:E1-LOC-*`）由私有索引解析到实际位置。

例：P0 的 `accepted_submission` 不在公开仓库中，按第 1 条在修订 24 主仓 ZIP 内找到。

## 4 被替代的条款

| 原条款 | 替代为 |
|---|---|
| D029：CTRL-E1-003 接任指挥中枢，正式状态由其接收后发布 | 用户为所有者；正式状态由受保护 main 上通过可信门禁的 PR 发布 |
| Drive 主仓为正式发布位置（`formal_publisher=DRIVE_CTRL-E1-003`） | `GITHUB_MAIN`；Drive 修订 24 冻结为历史资产 `E1-REV24-MAIN` |
| 新 ACCEPTED/REVISION 处置须中枢决定（`COMMAND`/`COMMAND_ACCEPTANCE`） | 须用户决定（`USER_OWNER`），并有候选之外的用户授权 |
| 状态与发布授权由中枢出具 | 用户在对话中明确指示后，施工方生成授权正文，登记为 Actions Secret（正文）+ Variable（SHA-256）。状态授权绑定基础与目标状态、投影、确切候选提交 SHA，有效期不超过 14 天，合并须在有效期内完成。门禁在候选验证时核对确切 SHA 和授权有效期；合并时点由操作流程控制。Secret 与 Variable 保存最近一次状态授权，下次状态推进时替换。P1d 使用合并提交并记录 GitHub 返回的 PR head、合并提交与合并时间 |
| D028 分工（GPT 指挥、Claude 实现、Codex 验证） | 双 agent 按任务互换施工与审查；网页 GPT 6 Pro 承担知识深研、专业研发与评审 |
| `AGENTS.md`、`infra/OPERATIONS.md` 中的中枢规则 | P1e 重写；在此之前，冲突处以本决定为准（`AGENTS.md` 顶部已注明） |

保留不变：专业语义 S01–S12 / A01–A09、标尺 E1_RC2、冻结规格、预登记门槛、先封存后揭盲、三类验收分列、全部失败与原件、W3→W4→M1→R1 依赖。

## 5 Drive 停写与私有索引承接

- 入口标注（就地写明 D032 与 GitHub 去向）：
  - 本候选内：公开仓 `00_START_HERE.md`、`AGENTS.md`、`infra/OPERATIONS.md` 顶部；
  - 合并后：Drive 主仓所在目录新增停写说明文件；Drive 指挥入口文档（状态 `command_document_url` 对应的文档）顶部加同样说明。
- 不修改或删除修订 24 及以前的任何原件。主仓 ZIP 内的 `00_START_HERE.md` 属于冻结原件，不重新上传（以免产生新修订）；从旧链接进入的窗口由上述 Drive 目录说明与入口文档说明导向 GitHub。
- 资产 ID → 实际地址的索引由私有仓 `E1-migration-evidence` 承接：P1b 分支合入其默认分支，并补入 3 个顶层定位字段的映射。公开仓只保存资产 ID、摘要与状态。

## 6 回滚

验证器只允许权威从中枢单向移到用户，且已变更的状态必须递增修订。因此回滚不是把修订 24 原样提交回去，分三种情形：

| 情形 | 恢复步骤 | 授权 |
|---|---|---|
| A. GitHub 可用，发现本次切换的登记错误 | 以最后批准的 main 提交为基础，提交修订 26 的更正（仍为用户所有者权威），经 PR、两项必需检查与新的用户授权合入；本次提交与失败记录保留 | 用户 |
| B. 已合入 main，但 GitHub 回读显示超期、身份不符或结果无法确认 | 暂停依赖该切换的发布与状态推进，保留合并回读和异常证据。由用户明确选择追认或更正，以新授权通过 PR 提交修订 26。门禁在 PR 验证时检查授权，不能替代对合并时点的回读 | 用户 |
| C. GitHub 权限或项目不可用 | 冻结 GitHub 合并与发布。以任一本地 clone 中最后批准的 main 提交和 Drive 修订 24 快照（主仓 SHA-256 `fc037c99…ada7a`，状态 SHA-256 `545c221f…be81`）为恢复源，期间只读、不发布新状态。若要恢复 Drive 发布，须由用户明确决定；GitHub 恢复后，先由用户批准恢复中枢权威所需的验证器变更（独立审查的 PR），再以更正修订对齐两侧 | 用户 |

## 7 合并程序

1. 确切候选通过独立审查；用户批准登记授权与仓库设置。
2. 本次合并明确选择 merge commit；操作前确认仓库支持此方式。
3. 为确切 PR head 生成授权并登记 Secret 与 Variable，派发可信运行。
4. 两项必需检查对同一 head 通过后，紧邻 API 调用复核 head 和 UTC 有效期。仍在有效期内才按该 head SHA 发起合并，已到期则停止并按授权流程更新后重验。
5. 回读并记录 GitHub 的 `mergedAt`、PR head、合并提交 SHA 及 main 的实际修订与决定。只有时点、身份与修订 25 / D032 均一致才执行获准的 Drive 停写标注与私有索引承接。超期、身份不符或无法确认时转 §6 情形 B。

## 8 残余风险

- 两个 agent 使用同一 GitHub 账号，账号级权限理论上可写 Secret/Variable。这与中枢时期由 agent 代登记的风险相同，未新增。登记只在用户明确指示后执行并留记录。需要账号级隔离时可另设第二账号（计划 D4，可选）。
- 合并时间取 GitHub 的 PR `mergedAt`，记录实际合并提交。合并前查询与调用之间仍有时间窗口，按 §7 回读后判定；流程控制不把该窗口冒称为服务端强制门禁。main 的写入约束仍取决于分支保护持续有效。
