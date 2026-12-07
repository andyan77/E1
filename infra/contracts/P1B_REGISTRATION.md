# P1b 登记材料整理（不推进正式状态）

依据：实施计划 v0.3 第 6 节 P1b；规则见 `infra/contracts/P1A_MIGRATION_BASELINE.md` 第 3 节。施工：Claude Code。
本步只整理材料，正式状态推进在 P1d。

## 1 产出

| 文件 | 内容 |
|---|---|
| `infra/contracts/p1b_asset_registry.json` | 修订 24 前后相关的 55 个交付资产：资产 ID、文件名、SHA-256、字节数、摘要依据、处置说明；W3 链条另分列原提交状态、工作中枢处置、正式状态；W3-4A 完整包登记 4 个恢复分卷；不含任何定位地址 |
| `infra/contracts/p1b_task_field_draft.json` | 工程投影删去的 36 个任务级字段与 2 条证据字段的恢复草稿；仅存于修订 24 主仓的 45 个路径写为 `asset:E1-REV24-MAIN#<路径>`；2 个 Google 地址写为不透明 `asset:E1-LOC-*`；W3 `review_dispatch` 含封存轮次结构与匿名案例 ID，按 G1 同一判据不公开，只留修订 24 原件指针与原值摘要（`withheld` 列表） |
| `infra/migration/restore_task_fields.py` | 生成上述草稿的确定性脚本：校验 Drive 状态摘要；顶层字段集合与值（3 个定位字段除外）、任务 ID 及顺序、决定须一致；同名字段不一致、公开侧独有字段、恢复字段集合偏离 P1a 映射即失败；私有索引必须写在公开树之外 |
| 位置说明 | 登记材料位于 `infra/contracts/`：公开门禁 G1 只允许 `infra`、`tools` 等根目录 |
| 私有索引（私有仓 `E1-migration-evidence` 分支 `p1/private-index`） | 资产 ID → 地址映射、实测摘要原始表、引用上下文、计划与审查原文 |

## 2 核对结果

- 首轮 36 个文件全部实际下载并计算 SHA-256（流式，不落盘）。
- 复审补登 4 项：W3-2 专业冻结、W3-3 全部原答封存包、W3-4A 传输回执取 W3-4B 保存的原件副本实测（`MEASURED_LOCAL_COPY`；W3-2、W3-3 的 Drive 位置取自 W3-4A 冻结记录，未实时回读）；W3-4A 完整专业交付包按原记录摘要登记为逻辑资产（`RECORDED_NOT_REMEASURED`），4 个分卷摘要与字节数来自传输回执，分卷字节和等于完整包字节数。
- 第 2 轮复审补登 W3-R1 交付 4 项：专业包、材料包（两包合并才构成完整交付）、预注册、传输回执，均按 W3-R1 接收记录的原记录摘要登记（`RECORDED_NOT_REMEASURED`）。
- 26 个与原记录登记摘要一致；其余 10 个原记录未登记该文件摘要，以本次实测为准，其中 4 个另与 Codex 本地工作目录副本摘要一致（STAGE1、D031 工程包、D030 私有检查点、D030 专业复核包）；已有记录的 W3-1、W3-4B、ARCH-4 本地副本也与实测一致。
- **历史记录缺陷**：`deliveries/W3/W3_CODEX_ENGINEER_03_001/round5_unblinding_checkpoint_D030.json` 登记的专业复核包摘要只有 62 位（`…3cb3eb1be`），实测完整值为 `cfff16fe574820e4b1f1db77bdf73cc997157bf699affab7987393cb3eb6b1be`。文件与本地副本一致；历史原件不改，在资产登记中以实测值为准并注明。
- 第 3 轮复审补登 W3-2 冻结记录列出的 10 个补证盲评派发包（`W3-2-BLIND-PKG-01..10`，匿名包名；序列/条件只在私有索引）及收录它们原字节的 `W3-1-CODEX-FULL` 容器，均为本地副本实测，10 包摘要与冻结记录及 FULL 容器成员三方一致。

### 登记范围与同类排查规则

- **登记范围**：修订 24 之后产生或被处置的独立交付包。修订 24 及以前的交付（W1/W2/C1/C2、D020 材料池、D021–D030 各轮派发与封存包、RC2.7 基线等）由 `E1-REV24-MAIN` 内的原始记录携带其摘要与处置，不在本表逐包重复登记。本轮排查中归入此类的 27 个摘要均已在修订 24 解压树内的原始记录中找到（清单含原记录位置与排除理由，存于私有索引 `pre_rev24_exclusions.tsv`）。排除依据是原件中的交付与处置身份，而不仅是摘要在旧记录中出现；若某对象在修订 24 之后有新交付或新处置，仍须单独登记。
- **排查方法**：对 Codex 本地工作目录、修订 24 解压树、D031 冻结包及工作中枢记录内全部 JSON，提取所有带 `.zip` 名称或 `*_zip/_archive/_package_sha256` 字段的摘要引用，与本表（含分卷）比对。未登记者逐项归类：① 修订 24 及以前的交付（见上条）；② W3-1 重建等价检查产生的重建包摘要（`rebuilt_candidate_validation`，非交付物）；③ 已登记包内成员（如 ARCH-2 授权引用的 4 个摘要为 `W3-ARCH-PRO` 包成员，已逐一核对）；④ 恢复辅助文件（W3-4A 的 `parts-manifest.json`、`reassemble.py`、`archive-info.json`，位于包外，四分卷摘要与拼接规则已足以恢复）；⑤ 逐案行摘要与原答摘要（不是包）。

- **自查发现（第 4 轮审查后）**：首版草稿把 W3 `review_dispatch` 原样写入公开文件，含评审序列↔匿名包对应与匿名案例 ID，被公开门禁 G1 拒绝；四轮审查均未发现。已改为不公开该值，脚本以 G1 同一判据自动判定并有对应测试。
- 两侧状态：31 条决定一致；同名字段全部一致；差异仅为工程投影删去的字段与 3 个顶层定位字段。

## 3 处置阶段（不升级）

W3 链条（W3-1 及其 FULL 容器与 10 个补证派发包、W3-2、W3-3、W3-4A、W3-4B、R1 及其交付包、R2）分列 `submission_status`、`working_disposition`、`formal_status`：例如 W3-1 为 SUBMITTED / ACCEPTED_ENGINEERING_WORK_PACKAGE；R1 为 SUBMITTED / ACCEPTED_DEVELOPMENT_RECORDS_ONLY，后经 R2 结案记录登记 CLOSED_NOT_ESTABLISHED；P1d 起全部 55 项均填写 `formal_status`：`FORMAL_BASELINE_REV24` 1 项（修订 24 正式主仓）、`IN_REV24_FORMAL_RECORD` 3 项（修订 24 正式记录已按摘要引用并处置）、`NOT_IN_FORMAL_STATE` 51 项（50 项为修订 24 之后的提交或工作处置；另 1 项为 D030 私有检查点，修订 24 正式记录未按摘要或文件名引用；均未获正式处置）。R2 五个交付对象逐项注明由 `W3-R2-CLOSURE` 绑定结案。


资产登记的 `disposition_note` 逐项保留原状态：SUBMITTED、`DEPLOYMENT_VERIFIED_PENDING_CONTROLLER_ACCEPTANCE`、`PREP_ACCEPTED_PENDING_AUTHORIZED_PUBLICATION`、BLOCKED、NOT_RUN、`CLOSED_UNSUCCESSFUL_FINAL_BOUNDED_ROUND` 等。CTRL-E1-004 作出的处置按"用户授权工作中枢、非正式发布"登记，进入正式状态时由用户决定是否追认。

## 4 待 P1c/P1d

- P1c：兼容验证器，使状态可携带恢复字段、资产引用与新权威。
- P1d：在新基线上提交恢复后的状态与资产登记，登记用户切换授权（候选之外），激活。
