# RC3 工程接口契约

面向 D017 的文件式 JSON 入口为 python -B -m rc3 请求.json。请求使用 operation 与 input，输出带语义版本和 result。需要来源时以 --bundle BUNDLE_ID=本地目录 注册每个包。需要原收益或原接入判定时以 --calibration 指向原 RC2.7 校准材料目录。

来源引用由 bundle_id、path、sha256、pointer 组成。pointer 使用 RFC 6901，文件摘要以原字节计算。fixture_pointer 仅在调用者提供已核验 fixture_ref 时解析在该夹具内部。材料通过题族、稳定材料 ID、版本和内容摘要绑定。合成记录需保留合成标记。

| 入口 | 输入与结果 |
| --- | --- |
| evaluate_case | CASE_RECORD 包络。comparison 传 scope、variant_refs、task_ref、condition_ref 和 context。materials 为实际带摘要的资料引用。PAIR 的 judgment.grade_binding.a/b 传各侧 grade 来源与材料 ID、版本、任务、条件、轴、证据阶段。返回原裁决及 derived 中的来源有效性、比较可比性、数值同档、原档差和有依据的资格。 |
| professional_record / condition_view | 接收专业主体提交的范围、方向、决定性关系、证据位置、收益、代价、权衡、改选条件和实际来源。DIRECTIONAL 选当前材料，EQUAL 传专业依据，CONDITIONAL 明列条件分支，INSUFFICIENT_MATERIAL 记录相应缺件。集合摘要的成对档级为空。 |
| stable_display / material_binding | 输入原显示标签或按材料登记的版本和摘要。换位方向按稳定材料 ID 比对，失配沿声明的依赖列表定位。 |
| check_score / compare_scores | 合法数字是非布尔整数 0–3。U 需相应缺证说明，NA 需真实适用性登记及专业确认，未答保留 null。每侧来源有效与双侧比较可比分开。实验阶段收益仍取原接入评估输出。 |
| eligibility | 读取任务预先登记的必要条件及逐项核验来源。冲突为 INELIGIBLE，有缺项或未知为 UNRESOLVED，全覆盖为 ELIGIBLE。明确零项允许空核验。 |
| pair_set | 保留 PAIR 的原边、条件、同条件循环、未审关系及已提交的集合建议。集合建议来源单独登记。 |
| disagreement | 校验不同实际原答、绑定各自原答的真正封存、共同条件和协调确认。合成格式记录保持 NOT_RUN。事实纠正分支保留原答和纠正来源。 |
| count_families | 输入逐行 reviewer、family、任务、条件、检验、配对、轮次身份与事前登记。题族去重，未登记主比较保留各对。 |
| knowledge_use | 命中、输出位置处的实际采用、原接入归因分别报告。贡献须有已核对 RC2.7 判定、实际对照、封存、时序和关系证据。 |
| material_availability | 保存本次包的缺件与完整材料中已观察到的缺陷，专业主体填写相应的结论范围。 |
| diagnostic | 输入 plan_ref 及可选结果。现行 D017 四份计划可原样读取。结果要引用先于实际观察的预测锁、对应运行及原关系证据。原预测结果、新关系和新假设各自记录。 |
| inherited_integration / with_legacy_result | 原输入经 RC3 预算域检查后直接调用 RC2.7。包装的专业裁决、原 quality_cost、原 case_status 各保持自身来源。 |
| adapt_w1_pair / adapt_w1_candidate / adapt_b_review | 读取冻结来源，生成只读过渡视图，保留原答、原档、封存及指向 B 重读的来源。 |

校验拒绝时 CLI 返回 2 并保留结构化原因。成功返回 0。专业证据不足、采用资格未定和比较不可比是有效结果状态。合成示例只说明记录行为。专业判断及实验效力按对应任务取证。

