# E1 RC3 项目协作

> **D032（修订 25）起指挥中枢协作协议已取消**：项目由用户直接持有，GitHub 受保护 main 为唯一正式来源，正式状态推进与处置须用户授权。本文件下方的中枢规则待 P1e 重写；冲突处以 [D032 切换决定](infra/contracts/P1D_CUTOVER_DECISION.md) 为准，历史路径按其第 3 节解析。

作者、工程和指挥角色开始工作时读取00_START_HERE.md、03_STATE.json、02_SEMANTIC_CONTRACT.md及当前任务计划。

按当前角色和task_id执行；评审角色在原答封存前仅使用中枢派发的独立子包（含包内语义与标尺），不读取主仓、指挥入口或协调资料。

遵循本次用户目标：深度、审美、判断、取舍优先；语义一致；表达采用结论、证据、成立条件和下一动作。

工作窗口在deliveries/<task_id>/<submission_id>/提交成果和回执。正式状态由现任指挥中枢CTRL-E1-003接收后发布（D029接任，基础修订21）。

接续检查命令：python tools/verify_handoff.py --root . --output ../handoff_receipt.json

专业标尺、扩展规格、语义版本和状态修订分别记录。所有实跑与评审按真实完成内容登记。


W3当前接续：D020材料与MODEL参考冻结；D021匿名编排已验收。05/06分别只领取各自当前轮ZIP；每轮新上下文，原答及回执先封存再派发下一轮。

D022首轮传输修复：中枢按 `deliveries/W3/W3_CODEX_ENGINEER_03_001/initial_transport_D022.json` 分别派发独立Drive目录与有效恢复清单；原D021匿名包字节不变，评审不读取本登记。

D023：05/06首轮原答均已封存，未揭盲。按 `deliveries/W3/W3_CODEX_ENGINEER_03_001/round2_dispatch_D023.json` 分别派发下一轮20题；只给评审专用目录和清单，新上下文，不透露处理组别。原答、原回执及格式映射保留于私有封存归档。

D024：两位评审第二轮原答及回执已封存，均因明确报告沿用既有会话而不符合每轮新上下文。中枢仅按D023原包和清单重派本轮至用户分别新建的独立会话。不得告知新评审原答、结果或处理组别；原失败记录见 `deliveries/W3/W3_CODEX_ENGINEER_03_001/round2_review_seal_D024.json`，不修改已冻结材料和参考。

D025：D025第二轮重评05/06各20题接收核验及原字节封存，按自报过程隔离接收，非平台认证。D024不合格尝试保留但不计数；每人有效44/92。分别新建独立会话，仅领取D025对应下一轮20题包；先封存本轮再派发，未揭盲。 中枢专用：`deliveries/W3/W3_CODEX_ENGINEER_03_001/round2_retry_seal_D025.json`、`deliveries/W3/W3_CODEX_ENGINEER_03_001/round3_dispatch_D025.json`。

D026：D026第三轮05/06各20题接收核验及原字节封存，按自报过程隔离接收，非平台认证。05主评19题及独立子评审1题单独登记，归属偏差留待最终分项复核，不将其自动计为主评审表现。每条评审序列收到64/92输入。分别新建独立会话，仅领取D026对应下一轮20题包；先封存本轮再派发，未揭盲。 中枢专用：`deliveries/W3/W3_CODEX_ENGINEER_03_001/round3_review_seal_D026.json`、`deliveries/W3/W3_CODEX_ENGINEER_03_001/round4_dispatch_D026.json`。

D027：D027第四轮05/06各20题原答及回执完成技术核验、原字节封存；自报过程隔离接收，非平台认证，05两处阅读顺序问题及任务内压缩/中断保留；第三轮05子评审1题归属例外保留。每条序列收到84/92。分别新建独立会话仅领取各自D027最后8题包，先封存全部原答，再统一揭盲复核。D028新分工W3闭环后生效。 中枢专用记录：`deliveries/W3/W3_CODEX_ENGINEER_03_001/round4_review_seal_D027.json`、`deliveries/W3/W3_CODEX_ENGINEER_03_001/round5_dispatch_D027.json`。

D028：W3闭环后按用户批准的新分工执行；读取 `deliveries/COMMAND/CTRL-E1-002_EXECUTION_HANDOFF_001/EXECUTION_HANDOFF.md`。保留原专业语义、任务依赖与验收门槛，工程端一站式实现、独立验证、渐进集成及交付，GPT专注专业研发和验收。

Git 工程接续入口见 [工程运行说明](infra/OPERATIONS.md)。正式 Drive 原件的接续校验在授权解包目录执行。工程 clone 使用独立的文件清单与外部回归输入。

## 统一契约交付接续（INFRA-CODEX-01）

- GPT：专业研发、契约冻结、专业裁决及验收。
- Claude Code：契约驱动实现及模块集成，不替代独立验证或中枢裁决。
- Codex：独立工程验证、真实实验、可信回归及交付；保存失败证据与确切候选/验证器 SHA。
- CI：自动化强制验证，拒绝缺失、空验证、跳过及未绑定证据。
- 中枢 CTRL-E1-003：最终验收、确切候选合并裁决及独立正式发布授权；工程通过不自动授权发布。

新窗口读取远程主仓本规范、当前正式状态及 [工程接续](infra/OPERATIONS.md)，不依赖历史聊天口头约定。契约覆盖及待研发边界见 [覆盖清单](infra/CONTRACT_COVERAGE.md)。控制测试使用独立冻结夹具，严禁修改正式状态以通过测试。保留历史失败，未实现模块不计通过，不提前启动 W4。
