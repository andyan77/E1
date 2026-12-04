# C2 工程执行报告

D017 指定的 RC3 扩展已经实现。入口可处理来源与材料身份绑定、同档比较、专业裁决及决定性关系、收益与代价、条件改选、候选集、必要条件、合理分歧、题族计数、知识采用与反向诊断。源自 W1、封存 A、B 重读和 R_002 的记录保留来源关系，模型和合成身份随记录呈现。

| 取证范围 | 实际结果 | 证据 |
| --- | --- | --- |
| 主仓修订 11、冻结来源 | 接续校验 3,344 文件通过，21 项冻结文件与原包逐项摘要一致 | evidence/clean/handoff.json、evidence/clean/input_binding.json |
| D017 工程行为 | 24/24 向量，35/35 定向子例，233 项按冻结预期比对 | evidence/clean/vectors |
| 历史适配 | 31 对及 12 组集合通过。B 层 40 条单作、31 对、12 组集合、18 条条件裁决及 9 条修订读回 | evidence/clean/vectors/w1-migration.json、evidence/clean/controls/extra-controls.json |
| ENGR-N01 与预算 | MODEL 原答与回执绑定、HUMAN 误用别名反例通过。11/11 预算用例及 10/10 工程控制通过 | evidence/clean/controls |
| RC2.7 原完整回归 | WSL 原入口和干净解包复跑均退出 0。各 29,997 项检查，429 项有效继承断言，其中 421 项与原期望一致，8 项与冻结更正一致，涉及 4 例。11,695 个包文件核验，8,886 个原基线保护文件。两个输出校验清单各有 2,312 项重算一致 | evidence/rc27-first.tgz、evidence/rc27-clean.tgz、evidence/rc27-replay-comparison.json |
| Windows 原生 C2 | 修复深路径解包后，新目录恢复、接续、行为向量和定向控制均退出 0 | evidence/clean/clean_run.json |
| Windows 原生 RC2.7 | 原 29 例评分子入口先报夹具路径集合不匹配，随后外层读取缺少的 baseline 键，进程退出 2。C2 调用器保存第一失败子进程、原始回执和退出码 | evidence/windows-wrapper/replay_comparison.json、evidence/windows-wrapper/scoring_failure.json |

## 根因与处理

- 首轮行为复验发现 C2 存在四处输入适配问题。实际 NA 确认字段和封存字段与读取假设不同，四项约束的空核验子例只声明登记 ID，B 原答状态与中枢接收状态分属不同来源。另有条件候选的分支存于已引用原配对。修复读取点后重跑冻结原输入。B 层新增复验支持整条评分记录、字段级评分和条件裁决三种原答定位。早期失败保存在 evidence/attempts。
- Windows 干净解包首次失败的目标路径为 261 个字符。C2 解包器改用 Windows 扩展路径，重新从原 ZIP 解包，再执行接续、向量和定向控制。
- RC2.7 Windows 原生历史缺陷仍待上游移植。原评分工具用原生路径字符串与冻结的 POSIX 相对路径作集合比较，导致 v2_legal_y_na 拒绝。原聚合入口随后试图从失败回执读取 baseline，暴露次生 KeyError。C2 包装器保留两个诊断并传播退出码 2。完整 RC2.7 验收走已验收的 WSL 入口。若上游另行移植，建议只在评分夹具集合比较处使用 POSIX 相对路径，并在聚合处按子进程结果先返回失败。以冻结 29 例、原失败场景和完整校准包复验移植。
- 预算误判来自原 isinstance(value, int) 接受 bool，且未检查非负。C2 在新入口拒绝这两类输入，保留原运行器用于历史回归。合法数据与缺值路径的算法输出按原运行器复算一致。

## 结果边界

W3 评委能力、W4 真实干预与 R1 真实图谱效力继续使用各自验收。四条开发诊断计划在本提交中保持 PLANNED_NOT_EXECUTED。DX-F03 的正反控制覆盖原关系可得三种独立结果与新关系并存，新动作线无法替代原关系的证据。窗口 01 负责接收、验收和发布。

