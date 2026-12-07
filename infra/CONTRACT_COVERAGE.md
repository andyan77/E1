# E1 契约覆盖与证据登记

本清单描述可执行工程门禁及当前不可自动化边界，不是运行回执。PASS 须有确切 SHA 的实际记录；已冻结专业语义、历史判据及失败证据原样继承。

| 契约范围 | 实现／验证器 | 必需实际测试与判据 | 证据位置 |
| --- | --- | --- | --- |
| [F01–F08 项目范围](../02_SEMANTIC_CONTRACT.md#6-专业判断函数模型jf-10) | 入口、计划、协作、回执、候选及审查适配；pipeline.py semantic | 机器核作用域完整、引用、当前任务/状态与候选实际原文字节绑定 | 工程交审回执；专业能力和知识增益另验 |
| 语义版本、状态 schema、六状态、依赖及来源摘要 | state_validation.py；pipeline.py tree/semantic | G1 文件清单精确覆盖；G2 状态版本、依赖、来源绑定；状态控制测试 | G1/G2 CI 日志；可信 binding |
| 状态迁移、授权、历史证据及决定 | state_validation.py；trusted_workspace.py | 独立固定迁移夹具；连续三次合法修订、完整有序路径、缺授权、错摘要、旧证据改写、数值类型篡改、依赖倒序拒绝 | 必需控制日志；trusted_binding.json 的 state_verification |
| S01–S12、A01–A09、DX-F03 的工程表达、RC3 数据与文件接口 | C2 rc3；冻结接口及规格索引 | 原 C2 tests/replay.py 的24向量/35子例；check_boundaries.py 的11预算/10工程控制；字段、来源、迁移及反例 | vectors/summary.json；boundaries/summary.json；原详细判据及日志 |
| C2 独立行为与 CLI | modules.json；checks/c2.py；verification.py | 六项登记断言：同档优劣、非法方向、布尔档级、MODEL别名、HUMAN拒绝、未知操作；真实输出及可信谓词 | integration_report.json；verification/C2/运行ID/report.json及输入输出摘要 |
| RC2.7 / RC3 继承 | pipeline.py restore/semantics/regression；原 C2 测试及冻结输入 | 两份 ZIP 摘要，Revision 11原接续；RC2.7 29,997 checks/429有效断言、421原匹配/8明确修正、4影响案例及原件保留；C2向量/边界 | revision11_handoff.json；inherited/replay_comparison.json；vectors、boundaries |
| 候选、验证器、契约、版本、运行资源及证据绑定 | trusted_workspace.py；verification.py；modules.json | 真 Git 对象装配、新增/删除资源、拒绝未登记路径、伪造报告、空断言、错SHA、缺证据及超时 | 必需控制日志；trusted_binding.json；模块/集成摘要 |
| 跨模块依赖及集成 | modules.json；trusted_workspace.py；pipeline.py integration | C2 实际 CLI；已实现模块依赖闭包；未登记实现和缺依赖拒绝。W4、M1-V2/V1、R1尚无实际实现，不运行、不计 PASS | integration_report.json 的 modules / not_implemented |
| 安装运行与交付 | engineering.yml；trusted-regression.yml；OPERATIONS.md | 干净 clone，固定SHA，Python 3.10历史恢复，断网容器；受保护 main 的新版完整CI须独立复跑 | 精确SHA的Actions运行与部署回执；候选与main分开 |
| G5 发布授权与隔离 | release_gate.py；formal-release.yml；分支/标签规则 | 隔离合成许可及拒绝，真实运行身份与目标SHA、未验收任务、缺/错授权、证据篡改拒绝；不产生正式标签 | 必需控制日志；平台规则读回；正式授权另行登记 |

## 强制执行与边界

`control_inventory.json` 逐项列出必需控制测试；公开 CI 与新版可信工作流运行 `python3 -B infra/run_controls.py`，登记与发现的测试必须一一对应，所有测试实际运行成功，无跳过、预期失败或空套件。新增验证契约须同步清单、独立测试与审查。清单门禁本身包含正反例控制。

原 C2 行为向量、边界和继承测试不得替换或缩减。工程表达检查不等于 S01–S12、A01–A09 所有专业判断均已自动化；专业裁决、作品质量及真实效力由执行和独立审查方按原验收标尺取证。未实现模块及跨模块实际行为须在契约冻结后登记独立断言并实跑，不能用占位测试冒充。部署报告、门禁反例证据及 receipt 必须记录本次实际运行结果；未执行标记 NOT_RUN，不外推历史结果。
