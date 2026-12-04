# C2 正式执行交接（D017 / Revision 11）

W2已ACCEPTED；C2 READY。执行窗口03（CODEX_ENGINEER）。项目语义0.2.0，专业标尺E1_RC2，扩展规格E1_RC3_EXTENSION_1.0.1，语义增补E1_RC3_SEMANTIC_ADDENDUM_1.0.1。

先运行主仓接续校验器。读取 `03_STATE.json`、`02_SEMANTIC_CONTRACT.md`、`01_IMPLEMENTATION_PLAN.md` 的C2及 `deliveries/W2/W2_FINAL_ACCEPTANCE/frozen_spec_index.json`。按索引读取现行规格与工程接口，核对摘要。按需要恢复R_001完整原包和R_002局部包到独立工作目录的同一级，不覆盖历史版本。原提交的版本/候选状态为历史记录，以D017生效身份执行。

1. 使用C1已验收RC2.7基线、接口建议和W2冻结规格完成最小可运行扩展；旧算法、档级、原回执与历史失败记录保留。
2. 实现材料及评分来源绑定、比较可比性、同档比较、软代价与硬约束、成对与候选集合、合理分歧与条件选择、实际主体及题族计数、采用与贡献分离、诊断记录。专业判断由实际专业主体承担，程序只实现可核对规则及证据流程。
3. 逐项真实执行24个行为向量；12项指定向量的35个子例逐项保留实际输入、输出和断言。W1原记录作为只读适配证据，合成测试保持合成身份，不根据expected补造输入。
4. 完整原回归：沿C1 WSL入口复跑；核对429个有效原断言及此前29,997次检查的可比范围，记录新增/差异和实际退出码。预算布尔/负数输入定向复验；Windows原生路径兼容与失败回执传播记录工程处理状态。ENGR-N01将MODEL来源的actor_model_ref作为actual_actor_ref的兼容别名，核对真实原答及回执来源。
5. 交付可运行代码、契约、最小示例、迁移说明、测试及完整真实执行证据，干净解包复跑；回执绑定Revision 11及语义0.2.0。不改W2专业裁决、不新增评分总分、不代替W3评委能力、W4干预或R1真实图谱验证。

原C1验收：`deliveries/C1/C1_CODEX_ENGINEER_003/acceptance.json`；本次验收：`deliveries/W2/W2_FINAL_ACCEPTANCE/commander_acceptance.json`。
