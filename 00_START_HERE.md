# E1 RC3 项目与接续入口

> **D032（修订 25）起指挥中枢协作协议已取消**：项目由用户直接持有，GitHub 受保护 main 为唯一正式来源；Drive 主仓冻结于修订 24 并停写。历史证据路径按 [D032 切换决定](infra/contracts/P1D_CUTOVER_DECISION.md) 第 3 节解析。

发布版本：E1_RC3_BOOTSTRAP_0.1.0

状态修订：26

语义版本：0.2.0

## 当前契约、任务和下一动作

1. [唯一有效项目契约](02_SEMANTIC_CONTRACT.md#6-专业判断函数模型jf-10)给出使命、交付、知识效力、验收与双 Agent 职责。项目范围标识 JF-1.0 与语义数据版本分别登记。
2. [正式状态](03_STATE.json)与[投影绑定](infra/state_projection.json)显示 Revision 26 / D033。P0、C1、W1、W2、C2 已接收。W3 继续 REVISION，W4 QUEUED。依据 [实施计划](01_IMPLEMENTATION_PLAN.md)执行 W3 原冻结口径。D031 的中枢字段对应历史发布及证据身份。
3. [W3 原身份核对](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/W3-IDENTITY.md)与[原判据回放摘要](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/W3-REPLAY.md)保存原 FAIL 及身份边界。[首次开发调用](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/README.md)归档该次运行。下方已实跑指针仅标识公开登记。
4. [W2 冻结规格索引](deliveries/W2/W2_FINAL_ACCEPTANCE/frozen_spec_index.json)、[C2 运行接口](deliveries/C2/C2_CODEX_ENGINEER_001/INTERFACE.md)和[工程覆盖](infra/CONTRACT_COVERAGE.md)供核适用验收依据。旧公开投影及获准私有档案身份见[迁移索引](infra/migration_baseline.json)。

- 当前已实跑开发候选：[E1-JF-DEV-0.1](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/receipt.json)
- E1 审查试用：[专业补充入口](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/REVIEW-ADAPTER.md)
- [E1 全局协作绑定与恢复](infra/OPERATIONS.md#e1-全局协作绑定)
- [Issue #12 开工实跑、交审与 G1 开发证据](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/ISSUE12-START.md)。

## 当前执行动作

- 当前行动绑定：W3 / REVISION

上面的行动绑定供程序读取正式状态投影。W3 的[历史复算及 32 条补证](deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/W3-REPLAY.md)按原范围核验，旧 `next_action` 及派发主体只解释冻结历史。D033 登记 W4 路线 B，直接前置为已验收的 C2，W4 为 QUEUED。[W4 v0.3](infra/contracts/expert-review/W4_DEPENDENCY_CONTRACT_V0_3/W4_DEPENDENCY_CONTRACT.md)仍要求事实保障、真实试点与对照、评审可靠性和预算，READY 由独立核验及确切所有者授权办理。

## 实际研发接续

上方已实跑回执标识公开 DEV-0.1。[DEV-0.2 固定起点](01_IMPLEMENTATION_PLAN.md#目标与起点)按提交及运行器摘要识别。
当前受控开发候选、已完成验证、未交义务和下一动作只在[受控检查点](infra/OPERATIONS.md#e1-全局协作绑定)维护。
不同运行器、同名版本及固定供给的证据保持原身份。

按 [Issue #12](https://github.com/andyan77/E1/issues/12) 的[八项交付](01_IMPLEMENTATION_PLAN.md#10-issue-12-独立交付与接续)、
[研发组织](01_IMPLEMENTATION_PLAN.md#11-专业智能实施计划)和[交付判据](01_IMPLEMENTATION_PLAN.md#12-专业智能交付契约)
核适用范围。研发进展不改变正式状态或资源授权。盲评首判仅从独立子包进入。

## 新会话接续

执行与独立审查按 [AGENTS](AGENTS.md) 及[受控检查点恢复](infra/OPERATIONS.md#e1-全局协作绑定)核实现场后直接进入适用工作。封存盲评的首判入口是获准独立子包。提交使用[回执模板](templates/DELIVERY_RECEIPT.json)。实际采用、发布和正式状态迁移依项目所有者授权及相应受控门禁。

公开工程工作树运行 python3 -B infra/pipeline.py tree，按[工程操作](infra/OPERATIONS.md)执行语义、控制与回归。历史全量解包使用该包自带的原接续检查器、原清单与原发布记录。
