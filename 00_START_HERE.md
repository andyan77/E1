# E1 RC3 指挥与接续入口

> **D032（修订 25）起指挥中枢协作协议已取消**：项目由用户直接持有，GitHub 受保护 main 为唯一正式来源；Drive 主仓冻结于修订 24 并停写。本文件及下文的中枢、Drive 发布规则待 P1e 重写，冲突处以 [D032 切换决定](infra/contracts/P1D_CUTOVER_DECISION.md) 为准。

发布版本：E1_RC3_BOOTSTRAP_0.1.0

状态修订：25

语义版本：0.2.0

## 当前工作

本项目把 E1 从现有图谱集成校准基础推进到高阶专业价值鉴别与认知效力诊断。首轮从 V5 同素材编辑取舍展开，随后迁移至 V2 艺术与 V1 概念。

指挥中枢：CTRL-E1-003，用户正式指定接任CTRL-E1-002（D029，基础修订21）。接任记录：`deliveries/COMMAND/CTRL-E1-003_HANDOFF_001/handoff_record.json`；最新决定为D031（W3阶段一工程验收、专业裁决冻结；W3整体验收未通过）。中枢负责派发、整合、验收和正式发布。Web 作者负责专业研发；Web 评审窗口负责分离上下文后的评审；Codex 负责工程实现和实跑证据。

正式主仓：[access-controlled archive locator]

指挥入口文档：[access-controlled archive locator]

协作工作区：[access-controlled archive locator]

正式进度以本包 `03_STATE.json` 为准；入口文档展示同一状态修订。当前专业标尺版本为 `E1_RC2`，RC3 扩展规格为 `E1_RC3_EXTENSION_1.0.1`，语义增补为 `E1_RC3_SEMANTIC_ADDENDUM_1.0.1`。项目发布、语义版本、专业标尺、状态修订分别登记。

已完成：P0、C1、W1全量12/12验收（D011）。全量接收记录见 deliveries/W1/W1_WEB_AUTHOR_02_BATCH03_001_ACCEPTANCE.json。

W2：D017最终ACCEPTED；D016局部确认已完成。当前规格索引：`deliveries/W2/W2_FINAL_ACCEPTANCE/frozen_spec_index.json`。原A/B、作者及复核原件保持不变。

C2：D018工程ACCEPTED；独立实跑24向量、35子例、11预算、10控制通过；两份提交WSL完整回归各29,997项检查零失败，429项有效继承断言，原始证据已核验。Windows原生RC2.7已知路径待办及中枢额外Linux回归60秒超时保留；完整继承验收采用WSL。C2验收：`deliveries/C2/C2_CODEX_ENGINEER_001/acceptance.json`；完整提交及Revision11固定输入恢复见 `deliveries/C2/C2_CODEX_ENGINEER_001/archive_reference.json`。

下一步：W3 REVISION。D031原184条专业裁决冻结、Codex阶段一ACCEPTED；W3定向修订。Codex按原门槛完成历史终算，并准备32条固定补证候选（05/06为19/13）；修订实际材料、参照和匿名包经中枢冻结后才派发。保留旧失败，不启动W4。 决定与执行入口：`deliveries/W3/CTRL-E1-003_D031/freeze_and_revision_record.json`。

**W2协调侧接续（中枢／作者／工程；非A阶段评审材料）：** 原A/B包的固定链接、SHA-256、恢复规则及阅读子集清单见 `deliveries/W2/W2_WEB_AUTHOR_02_001/archive_reference.json`；交付核验记录见 `deliveries/W2/W2_WEB_AUTHOR_02_001/commander_intake.json`。A阶段窗口04不读取本主仓、指挥入口或B。

**W1_BATCH02 完整材料接续：** 主仓保存第二批回执、验收、原清单、精读和案例记录；全部142个交付文件的原始字节保存在 [完整提交ZIP]([access-controlled archive locator])，实际图版可直接读取 [43页图版]([access-controlled archive locator])。需要原图、独立路径、全部来源或复跑时，读取 `deliveries/W1/W1_WEB_AUTHOR_02_BATCH02_001_ARCHIVE_REFERENCE.json` 中的摘要与恢复步骤，再解包到项目根目录。主仓校验器核查实存文件，原提交清单用于完整子包校验。

**W1 全量材料接续：** 主仓保存第三批回执、验收、全量精读、案例记录与覆盖索引，完整原始材料见 [第三批与十二族整合ZIP]([access-controlled archive locator])，按 `deliveries/W1/W1_WEB_AUTHOR_02_BATCH03_001_ARCHIVE_REFERENCE.json` 校验恢复；[127页全量图册]([access-controlled archive locator]) 可直接审阅。[W2研发依据]([access-controlled archive locator])。

**D028用户确认的后续执行方式与新中枢交接：** `deliveries/COMMAND/CTRL-E1-002_EXECUTION_HANDOFF_001/EXECUTION_HANDOFF.md`。W3先按原协议闭环，W4起GPT 6 Pro负责专业研发和专业验收，Claude Code负责模块实现与渐进集成，Codex负责独立验证、实跑及完整交付。CTRL-E1-003已按D029登记接任。

## 读取顺序

作者、工程与指挥窗口：读取本文件 → `03_STATE.json` → `02_SEMANTIC_CONTRACT.md` → `01_IMPLEMENTATION_PLAN.md` 中对应任务 → 已接收的关联交付。

评审窗口：封存前只读取指挥中枢本次派发的独立评审子包（包括包内语义和适用标尺），无需读取主仓或指挥入口。评审子包提供任务、必要真源、匿名作品及空答卷；参考裁决、作者分析、处理组别与映射由协调包承载。提交原答及回执，由中枢封存后再进入揭盲复核。

跨窗口的数据载入采用 Drive 读取或主仓 ZIP 附件。每个窗口从最新已发布状态开始，登记实际模型名、任务与材料版本。

## 发布与接续规则

1. 指挥中枢为正式主 ZIP 的发布者。工作窗口提交 `deliveries/<task_id>/<submission_id>/` 成果包与 `receipt.json`。
2. 回执登记 `base_revision`、`semantic_version`、成果、证据、实际完成内容和下一动作。回执提交状态为 `SUBMITTED`；中枢验收后记 `ACCEPTED` 或 `REVISION`。
3. 同一基础版本的不同任务可并行接收。旧版本交付按实际受影响部分核对；同一任务的冲突交付保留原件，并记录采用决定。
4. 每次派发、可复用成果完成、评审完成、验收决定或交接，都形成接续检查点。长任务按子任务提交检查点。
5. 发布顺序：准备完整候选包 → 校验 → 更新入口文档的状态投影 → 更新固定主仓 ZIP → 回读版本与摘要。窗口以主 ZIP 内 `03_STATE.json` 的修订号识别正式状态；发现入口修订不同，读取主仓修订继续。
6. 指挥窗口恢复时先读取最新主仓；新窗口接任指挥时，登记用户指定的接任会话与基础修订号，再继续已有任务。
7. 回执写入协作工作区，并将文件链接提交给指挥中枢。读取回执、验收与发布由中枢的实际运行回合完成。

## 仓库检查

在解压后的项目根目录执行：

```bash
python tools/verify_handoff.py --root . --output ../handoff_receipt.json
```

输出包含文件完整性、基线摘要、语义版本、任务依赖和接续状态检查。`MANIFEST.json` 保存交付文件的摘要与大小。RC2.7 原始完整包保存在 `baseline/E1_RC2.7_完整交付.zip`；基线来源记录见同目录 `SOURCE_RECORD.json`。

## 新窗口启动指令

### WEB_AUTHOR 专业作者

接续 E1 RC3 升级项目。指挥入口：[access-controlled archive locator] 。正式主仓：[access-controlled archive locator] 。你的角色是 WEB_AUTHOR，首项任务 W1。读取最新 START_HERE、STATE、语义契约和 W1 计划，按 next_action 开始。第一段报告 release_id、state_revision、task_id 和本次动作。交付实际作品材料、专业分析、来源证据及任务回执，登记窗口实际模型名。采用“结论—证据—成立条件—下一动作”的表达，使用统一术语。将成果写入协作工作区，再把文件链接交回现任指挥中枢CTRL-E1-003，由其验收与发布。

### WEB_REVIEWER 专业评审

接续 E1 RC3 升级项目，角色 WEB_REVIEWER。封存前只读取指挥中枢派发的独立评审子包及包内语义与原标尺。按子包中的任务、必要真源和实际作品独立判断；作者分析与参考裁决在中枢封存答卷后进入复核。交付明确选择、决定性关系、具体证据位置、收益与代价、成立条件；记录实际读入材料、实际评审主体、窗口、基础版本及接触范围。提交原始答卷和回执，待中枢封存后再处理分歧。

### CODEX_ENGINEER 工程执行

接续 E1 RC3 升级项目，角色 CODEX_ENGINEER，首项任务 C1。下载正式主仓 [access-controlled archive locator] ，读取 START_HERE、STATE、语义契约与 C1 计划。先运行接续校验器，按基线原公开入口复跑 RC2.7，保存命令、退出码、输入输出与摘要；再交付 RC3 扩展接口建议。按任务实现、验证和记录，回执绑定 base_revision 与 semantic_version。将成果写入协作工作区，再把文件链接交回现任指挥中枢CTRL-E1-003，由其接收和发布正式版本。

### COMMAND 指挥恢复或接任

恢复 E1 RC3 指挥工作。正式主仓：[access-controlled archive locator] 。读取最新 STATE、START_HERE、语义契约、实施计划及待接收回执。先报告当前正式版本、已验收里程碑、待处理交付和下一项可执行任务，再继续验收、协调和发布。遵循已登记用户目标与决定；每次发布递增 state_revision，更新采用决定及 next_action。现任指挥身份为 CTRL-E1-003；CTRL-E1-001、CTRL-E1-002的历史决定保留。

## 能力与协作依据

当前会话已具备 Drive 读写、Google Docs 编辑、本地文件处理、代码执行和协作审查工具。项目通过这些实际能力完成交付。

OpenAI 官方文档将持久化规格、计划和状态文件列为 Codex 长任务的协作方法；ChatGPT Projects 可承载相关聊天、文件与指令。项目接续以主动读取当前文件为操作步骤。

- https://developers.openai.com/blog/run-long-horizon-tasks-with-codex
- https://help.openai.com/en/articles/10169521-projects-in-chatgpt

