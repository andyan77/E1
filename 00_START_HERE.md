# E1 RC3 项目与接续入口

> **D032（修订 25）起指挥中枢协作协议已取消**：项目由用户直接持有，GitHub 受保护 main 为唯一正式来源；Drive 主仓冻结于修订 24 并停写。历史证据路径按 [D032 切换决定](infra/contracts/P1D_CUTOVER_DECISION.md) 第 3 节解析。

发布版本：E1_RC3_BOOTSTRAP_0.1.0

状态修订：26

语义版本：0.2.0

## 当前契约、任务和下一动作

1. [唯一有效项目契约](02_SEMANTIC_CONTRACT.md#6-专业判断函数模型jf-10)给出使命、交付、知识效力、验收与双 Agent 职责。项目范围标识 JF-1.0 与语义数据版本分别登记。
2. [正式状态](03_STATE.json)与[投影绑定](infra/state_projection.json)显示 Revision 26 / D033。P0、C1、W1、W2、C2 已接收。W3 继续 REVISION，W4 QUEUED。依据 [实施计划](01_IMPLEMENTATION_PLAN.md)执行 W3 原冻结口径。D031 的中枢字段对应历史发布及证据身份。
3. [W3 原身份核对](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/W3-IDENTITY.md)与[原判据回放摘要](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/W3-REPLAY.md)保存原 FAIL 及身份边界。[首次开发调用](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/README.md)归档该次运行。当前可调用的开发候选见下方登记。
4. [W2 冻结规格索引](deliveries/W2/W2_FINAL_ACCEPTANCE/frozen_spec_index.json)、[C2 运行接口](deliveries/C2/C2_CODEX_ENGINEER_001/INTERFACE.md)和[工程覆盖](infra/CONTRACT_COVERAGE.md)供核适用验收依据。旧公开投影及获准私有档案身份见[迁移索引](infra/migration_baseline.json)。

- 当前已实跑开发候选：[E1-JF-DEV-0.1](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/receipt.json)
- E1 审查试用：[专业补充入口](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/REVIEW-ADAPTER.md)
- [Issue #12 开工实跑、交审与 G1 开发证据](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/ISSUE12-START.md)。

## 当前执行动作

- Issue #12 的有界委托作为独立 P0 候选实施及前审，当前入口为 [候选契约和执行方式](infra/contracts/P0_BOUNDED_DELEGATION.md)。正式授权依现行 D032；W4 READY 按原准入推进。

- 当前行动绑定：W3 / REVISION

- [W3 已复算交付](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/W3-REPLAY.md)进入原范围的独立接收核验，正式 W3 仍为 REVISION。已完成的历史复算和 32 条补证保留。D033 登记 W4 路线 B，直接前置为已验收的 C2，W4 仍为 QUEUED。[已批准的 W4 v0.3 索引](infra/contracts/expert-review/W4_DEPENDENCY_CONTRACT_V0_3/W4_DEPENDENCY_CONTRACT.md)给出事实保障、真实试点与对照、实际评审可靠性与预算证据要求；READY 另经独立核验与确切所有者授权。
- 状态原件的 next_action 及旧派发主体描述冻结时的 W3 工作。当前协作、接收和派发按 F07–F08 与所有者授权；旧 next_action 不重新派发补证或授权任何新试验。

## 新会话接续

执行与独立审查角色见 [AGENTS](AGENTS.md)。按任务先报告实际所见版本和状态，再进入适用工作。首判阶段只领取获准的独立子包及适用规格。提交使用[回执模板](templates/DELIVERY_RECEIPT.json)。实际采用、发布和正式状态迁移依项目所有者授权及相应受控门禁。

公开工程工作树运行 python3 -B infra/pipeline.py tree，按[工程操作](infra/OPERATIONS.md)执行语义、控制与回归。历史全量解包使用该包自带的原接续检查器、原清单与原发布记录。
