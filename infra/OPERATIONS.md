# E1 工程仓接续

现行使命、协作与正式权限见[项目契约 F01–F08](../02_SEMANTIC_CONTRACT.md#6-专业判断函数模型jf-10)。从[正式入口](../00_START_HERE.md)取得状态、当前任务、候选和验收依据。工程投影以已生效的 03_STATE.json 和 infra/state_projection.json 为准，迁移基线保留原历史身份。

统一 PR #3 继承已合并 PR #2 及兼容提交和 PR #4 的有效实现；新增能力以最终候选 SHA 的独立裁决、远端两项 CI 与合并后同 SHA 实跑记录为准。不得以旧 main 验证器成功代替新版部署。

## 本地实跑

开发中先核受影响的接口、负例和实际消费者。普通查询不启动工程流程。下列命令分别用于清单检查、原始档案恢复与回放、干净提交集成。仅复核公开工作树时无需取得私有档案。提交、可信回归和发布仍执行各自全部必需检查，报告注明实际运行范围。

1. 在 Linux/WSL 执行 `git clone https://github.com/andyan77/E1.git`。WSL 建议放在 Linux 文件系统。复核本轮待审交付时，先切换到已审查候选的确切 SHA；正式部署只验收实际合并后 main 的确切 SHA。
2. 通过有权的 Drive 账户下载 `infra/assets.json` 登记的两份固定历史输入到仓库外目录。文件名分别为 `revision11.zip`、`w2-r001.zip`。通过已授权的资产入口取得两份原件。
3. 在工程仓根目录执行如下入口。输出和恢复目录应位于仓库外，prepared 应为新目录。

```bash
python3 -B infra/pipeline.py tree
python3 -B infra/pipeline.py restore --assets "$archive_input_dir" --prepared "$prepared" --output "$evidence"
python3 -B infra/pipeline.py semantics --prepared "$prepared" --output "$evidence"
python3 -B infra/pipeline.py regression --prepared "$prepared" --output "$evidence"
python3 -B infra/pipeline.py integration --output "$evidence"
```

固定回归环境为 Python 3.10。准备入口核验原 ZIP、W2 清单、RC2.7 外层及内层摘要，并调用原 Revision 11 接续检查。保留全部原断言。正常工程提交暂存明确文件后运行 `python3 -B infra/pipeline.py manifest` 并暂存清单。先运行 `python3 -B infra/run_controls.py`，提交后在干净工作树执行上述集成命令，报告才可绑定确切提交。输出目录放在仓库外。未来模块按下文先冻结验证登记，再提交实际实现；独立入口仍为 `integration --module <id>`。

统一 PR #3 包含模块登记、独立行为验证、可信装配及发布门禁。`infra/control_inventory.json` 与 `infra/run_controls.py` 强制运行全部登记控制，拒绝空套件、遗漏、跳过及预期失败；测试夹具不依赖正式状态。契约—实现—测试—证据及待实现范围见 `infra/CONTRACT_COVERAGE.md`。

## 资产恢复与持续运行

旧主仓完整 ZIP、作品、图谱和私有评审资料存于 Drive。工程库保留范围与 SHA-256，详见 `infra/migration_baseline.json`。工程状态是以原状态为依据的最小工作投影。私有评审子树、工作状态扩展和原答随获准受控档案保存。

工程库的 GitHub Actions 公共检查只运行可公开验证的代码。原始测试输入从授权 Drive 文件下载，准确文件名及摘要见 `infra/assets.json`。访问位置保留在对应受控资产登记。

维护者审核候选 SHA 后，将两份短效 HTTPS 物化引用临时配置为 `E1_REV11_INPUT_URL` 与 `E1_W2_INPUT_URL`，在受保护的 main 手动触发 `trusted-regression.yml` 并传入该 SHA。工作流从 main 的可信登记装配候选完整运行目录，包含新增、删除、资源及登记依赖；测试、判据和契约来自可信 main。GitHub-hosted runner 中断网容器读取两份按摘要校验的原始输入，运行原 G1–G4及必需模块断言。原档、原输出和内部日志不进入缓存、公开构建产物或公开日志；运行摘要只保留提交、验证器、已验证模块及报告摘要。维护者在运行开始后移除两个临时 secret。未配置两份链接时，可信检查仍从 main 执行必需控制、可信装配及状态授权核验；只有候选改动了必需模块的登记运行源时才强制要求私有历史回放，否则在运行摘要中登记“私有历史回放未运行（运行源未变）”。

## 状态、模块与证据

`infra/migration_baseline.json` 保存初始 D031 迁移事实，保持历史原样。`infra/state_projection.json` 绑定当前正式来源修订、原件摘要与工程投影摘要。公开 G1/G2 检查结构和绑定；可信装配另用 main 的基础状态验证候选迁移。普通代码提交不递增正式修订；正式状态更新须递增修订并保留历史决定、证据及已验收交付。

同一决定下的执行检查点可继续引用已有决定；新 ACCEPTED/REVISION 处置须有相应正式决定。跨快照推进提供有序迁移记录，检查每一步的前置依赖。私有回执只绑定路径和摘要，不要求公开原件。`infra/tests/fixtures/bootstrap/` 固定迁移原字节，仅作历史兼容与合成推进的独立测试输入；不得随正式状态更新刷新。状态及可信装配测试从夹具派生修订、决定与连续迁移，合成样例不构成生产授权。

正式新状态由有权主体依有效投影独立登记授权正文和摘要。仓库维护者把 `E1_STATE_AUTHORIZATION` 写入 Actions Secret，把 `E1_STATE_AUTHORIZATION_SHA256` 写入受控仓库 Variable。记录绑定基础/候选状态和投影摘要、修订、决定及迁移证据；用户所有者（V2）授权另绑定确切候选提交 SHA 与有效期，合并须在有效期内完成。这两个值仅供可信装配步骤读取，不进入候选运行容器；候选自行填写 authority 或摘要不能批准自身。D032 使用合并提交，合并前核有效期，合并后记录 GitHub 的 PR head、合并提交与时间。保留最近一次状态授权的 Secret 与摘要 Variable。超期或无法确认时按 [D032 第 6 节](contracts/P1D_CUTOVER_DECISION.md#6-回滚)处理。

W4 路线 B 验证器启用后，依赖登记仍在一次独立的所有者授权和确切合并中完成。V2 状态授权的 `w4_dependency` 绑定公开 D1 与获批 v0.3 契约的路径及摘要，另记录实际所有者批准 `approval_ref` 和 `approval_sha256`。登记时 W4 仍为 QUEUED，在现有 W4 metadata 的 `route_b` 定位获批契约、D1、批准决定和批准摘要。公开 D1 原件中的草拟交审许可不能代用；其他任务不得随此次登记而变动。

以后 W4 转入 READY 用另一份 V2 授权的 `w4_readiness`，绑定原契约摘要、实际就绪报告、覆盖预算、所有者资源批准、试点对照、独立事实依据、实际评审者可靠性及两份不同的盲评证据摘要。可信装配核档案原字节与已知摘要。证据的实际可读性、隔离、资格和专业效力由独立审查对私有原件确认。工程 PR、合成测试与本地装配均依原边界签收。

模块接入顺序：

1. 在既有 `infra/modules.json` 登记 `source_paths`、模块依赖、冻结契约摘要/条款，以及 `infra/checks/` 下的独立验证入口和必需断言 ID。登记 PR 不包含运行代码变化，按上一可信基线验证；独立审定后才成为下一次验证基线。
2. 提交实现及其资源。运行目录完整取自候选，测试/样例/契约保持可信来源；运行代码不得藏在验证控制目录，未登记的运行文件或资源必须先接入登记。
3. 按可信路径是否在基础或候选任一侧存在选择必需模块，候选 status 不决定跳过；删除实现也会验证并失败。未实现模块明确记为未运行，不计 PASS。
4. 每次集成运行已接入模块的必需断言；上下游兼容行为随对应模块的契约与套件实际接入。工程验证、专业验收和真实效力结论分别登记。modules.json 的 depends_on 是可信装配和 integration 选择独立工程模块时使用的运行依赖。W4 的 C2 工程基线继承既有登记。W4 正式直接前置从 03_STATE.json 和可信状态迁移读取。D033 登记 C2 为直接前置，W4 保持 QUEUED；C2 工程模块可用仍须与 W4 的实际就绪和所有者批准分别核验。M1-V2/V1 仅为工程模块标识。

`integration_report.json` 绑定 candidate/verifier SHA，引用每份独立模块报告及其可信进程内存计算的 SHA-256。报告绑定契约条款、必需断言、实际命令和输入输出摘要。缺必需断言、跳过、超时、错提交、缺证据或报告改写均不能通过。已有回执的 `checks` / `evidence_refs` 可直接引用该报告；历史回执原样保留。

新格式保留既有 CLI、字段含义与 C2 烟测日志。可选状态元数据放入 `metadata`；未知关键版本、状态及必需字段拒绝。早期封存记录继续用原校验器或显式只读适配，不补造历史字段。

## 本地独立装配

从已独立审查的验证器 checkout 执行装配，传入包含两个确切 Git 对象的仓库；不要从未审查候选中选择验证脚本。示例中的两个 SHA 必须先登记：

```bash
python3 -B "$verifier_checkout/infra/trusted_workspace.py" \
  --repository "$candidate_checkout" \
  --candidate-sha "$candidate_sha" --verifier-sha "$verifier_sha" \
  --output "$trusted_workspace"
```

本地装配默认标记 `LOCAL_REVIEW`，不能冒充远端已批准 main。只有 main 工作流使用 `PROTECTED_MAIN`。装配生成的 `infra/trusted_binding.json` 不提交 Git；它说明实际候选源码、可信登记、状态验证、未采纳控制变化及验证范围。

## 合并与发布

E1 采用仓库管理与独立审查分离。main 的分支保护要求通过 Pull Request、两项必需 CI 与审查问题解决，规则同样约束管理员。GitHub 的批准人数为 0，最后推送者审批要求关闭。保留禁止强推和删除 main 的设置。

独立审查者对精确候选提交出具裁决，执行 Agent 在获准合并前核对 PR head、审查裁决及真实 CI。代码变化后重新送审。正式发布仍须适用状态投影与用户授权，发布渠道、Secret 和标签按现行可信门禁。

`engineering.yml` 的 `E1 Engineering Gate` 与 `E1 Trusted Regression` 是两项独立合并条件。仓库计划必须支持且实际启用 `infra/branch-protection.json` 对应的保护，本库的维护者应在远端读回规则和反例证据。

G5 从受控渠道读取正式授权正文与独立登记摘要，核对 tag、main commit、状态修订、语义、专业验收及清单。GitHub 受保护 main 为正式状态源，历史 Revision 24 冻结保存在 Drive，按 [D032 第 3 节](contracts/P1D_CUTOVER_DECISION.md#3-路径解析规则)恢复。普通 PR、开发候选和范围交审不产生发布授权。

发布门禁核对最新 main push 结果，并回读可信状态对应的真实 workflow run，检查工作流、实际目标 SHA、main SHA、事件和完成结果；不以同名 bot 状态代替可信运行。`test_release_gate.py` 以隔离合成记录验证允许/拒绝逻辑，不创建生产授权或标签。R1 实际发布前还须核对受控发布主体的建 tag 权限，再完成真实发布及回读；逻辑正例不等于平台发布闭环。

## 切换及回滚

所有者依据独立核验的迁移回执、主仓摘要、Git 提交、权限、门禁实跑和冻结台账批准切换。发生权限或项目可用性故障时，继续使用已绑定 SHA-256 的 Drive 快照及其授权获取入口，冻结 GitHub 上的合并和发布。恢复要以最后批准的 Git 对象为源，从新分支提交可逆更正，通过 PR，保留既有提交与失败记录。

公开 G2 从 00_START_HERE.md 读取唯一的当前已实跑开发候选回执，并核该候选的 RUN-INPUTS.md 冻结读件、实际见证与状态动作。更新开发候选时登记新目录和该次实际证据，再替换入口指针；保存旧目录的原件和适用范围。试用审查入口独立选定。持有获准原始工作区时，执行 python3 -B infra/pipeline.py context --run-evidence <私有运行根>，从明文输入、原生读件、原生会话记录与原答重新核证。图像实际返回摘要与原图摘要分别保留。该命令并不验证专业解释，也不授予正式采用。

## E1 全局协作绑定

### 作用域与版本

受保护 main 决定正式状态。切换工作树时核实际提交、已授权的本地增量和安装身份。
main 在 538c807 的协作基线为协议 v2.0、peer-review 2.0.1。以下是本轮获准工作区新执行的绑定，不能据此认定 main 已采用。

- 从两端启用的 deliver-verified-modules 取得共同源，按角色使用同源施工、审查技能及适用细则。
  本轮确认为协议 v3.0 修订 5，PROTOCOL.md SHA-256 为 `2be4cf302e0330a3709eb4a3df5ca4cf9ceca045bdc2b4bf9eabceaffced89f9`。
  后端 scripts/peer_review.py 为 3.0.4-r5、补丁 r5.1，SHA-256 为 `6949c6188b0be5187f8c91b564b6778acd1ba0240b2c4376af5e98d38fda3bab`。
- 首次绑定、安装或策略变化、证据缺失时核两端角色入口、共同原文、适用细则、真实调用路径、版本及兼容性。
  恢复时复用仍有效的核验。仅使用已批准且身份相符的绑定，安装更新本身不改变项目授权。条件不符时不签受影响的范围。
- 旧冻结任务沿原候选、模型、材料、判据、后端及报告目录恢复。缺原条件时保留现场。新执行独立留证，不能拼接旧回执。
  W3/W4 冻结边界、P0 受控签发和 D032 正式授权保持原约定。

### 角色与实际交审

用户选择执行模型。协作研究与正式独审的获准模型为 GPT-6.2 Sol、Claude Opus 5.5。
普通交审显式请求 medium，记录请求与实测值，普通档位差异或缺失不单独阻断。研究按获准宿主或原生启动设置。
冻结及明确硬条件从原约定。按原生证据核实际响应模型，缺失或不符为 NOT_VERIFIED。

新会话交审依共同源 references/peer-review.md。以下为 AI 应用静态交审的参数示例。
caller 为真实发起客户端，common 为核准的施工技能根，candidate 为确切提交或明确冻结的 worktree，
task 为本轮原始要求和范围。按实际任务补入适用计划、变更、原件及消费者。报告沿获准仓外位置保存。

```sh
peer-review review --caller "$caller" --project "$PWD" --candidate "$candidate" \
  --common-root "$common" --protocol-sha256 2be4cf302e0330a3709eb4a3df5ca4cf9ceca045bdc2b4bf9eabceaffced89f9 \
  --review-domain ai --review-effort medium --require-opposite --task "$task" \
  --include 02_SEMANTIC_CONTRACT.md --include 01_IMPLEMENTATION_PLAN.md \
  --include deliveries/ENGINEERING/E1_JUDGMENT_FUNCTION_001/REVIEW-ADAPTER.md \
  --include "$object"
```

受限会话按需显式提供项目依据，核材料实际送达、读取、原件观察和结论范围。
清单、声明与静态阅读只支持各自证据等级。专业首判不得使用上述整包示例。复核开新会话，禁用 resume_review 及原生审查接续。
施工者消费反馈，按原要求修复、补证或据证取舍。

必要对向独审核双方实际家族与参与记录。只有对向明确额度耗尽且允许回退时，才核同向候选是否与实际施工者同版本、同档、
未参与实施、使用新会话且具备项目指定资格。必须跨家族的范围不得代签。超时、连接和普通调用故障先修通道。
Astra 施工后的 Sol 意见不满足同版本条件，Astra 也不自动取得正式审查资格。必要条件不齐时保留意见，
正式结论为 NOT_VERIFIED，继续其他获准工作。

### 材料及运行条件

| 角色 | 可用材料与限制 |
|---|---|
| 工程施工 | 按委托取工程、专业依据和研发记录，不能取得未授权的封存材料或控制独立裁决。 |
| E1 判断 | 业务输入、完整作品、对应内核与按臂获准的知识。排除工程计划、施工报告、检查点、历史评分和研发结论。 |
| 强原生 A | 同一业务任务、作品、事实和可比工具机会，不注入 E1 内核、专属知识或其他臂输出。 |
| 独立首判 | 仅独立子包的中性规则、任务、原件与允许真源。禁入接续、其他答卷、参照、组别及映射。 |
| 封存后比较 | 核首判封存记录，按授权开放匿名原答及必要参照，锁定比较后才揭示组别并核归因。 |

专业调用将工程指令、记忆、会话留存、工具和知识、模型档位、原始输入、证据保存分别控制。
各臂共同条件保持一致，变化部分独立记账。自主选择及初读计入全链，空供给有初读时仍须与纯 C 分列。
留存须有权限，临时调用同样保存获准的必要本地证据。核实际提示、图像、工具事件、宿主附加内容、原答及身份。
无法观察的部分保留未证。单一启动参数或未见工具调用不足以证明严格隔离。
历史受影响记录按原暴露及可比性限定主张，原记录和分母保持不变。

### 研发恢复

施工方仅在获准的 `.local/issue12/CONTINUATION.md` 顶部维护当前现场，历史只读。先核真实指向、所有权、有效授权和候选。
指针不可用时沿现有获准交接定位，或从 Issue #12、正式状态、契约和已核回执恢复可独立开展的工作。
缺件仅限制实际依赖。独审通过原通道返回，阶段交审按后端要求提供独立的验收材料，不跟随或整包复制研发检查点。
