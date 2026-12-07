# E1 工程仓接续

> **D032（修订 25）起指挥中枢协作协议已取消**：项目由用户直接持有，GitHub 受保护 main 为唯一正式来源；Drive 主仓冻结于修订 24 并停写。本文件及下文的中枢、Drive 发布规则待 P1e 重写，冲突处以 [D032 切换决定](contracts/P1D_CUTOVER_DECISION.md) 为准。

工程投影以当前 `03_STATE.json` 与 `infra/state_projection.json` 为准；初始迁移事实由 `infra/migration_baseline.json` 保留。正式发布仍由 CTRL-E1-003 在 Drive 管理，未获独立授权不切换。新窗口读取 AGENTS、状态、语义契约及任务依赖：GPT 负责专业研发、契约冻结、专业裁决及验收；Claude Code 契约驱动实现和模块集成；Codex 独立工程验证、真实实验、回归和交付；CI 自动强制验证；中枢最终验收及发布授权。

统一 PR #3 继承已合并 PR #2 及兼容提交和 PR #4 的有效实现；新增能力以最终候选 SHA 的独立裁决、远端两项 CI 与合并后同 SHA 实跑记录为准。不得以旧 main 验证器成功代替新版部署。

## 本地实跑

1. 在 Linux/WSL 执行 `git clone https://github.com/andyan77/E1.git`。WSL 建议放在 Linux 文件系统。复核本轮待审交付时，先切换到已审查候选的确切 SHA；正式部署只验收实际合并后 main 的确切 SHA。
2. 通过有权的 Drive 账户下载 `infra/assets.json` 登记的两份固定历史输入到仓库外目录。文件名分别为 `revision11.zip`、`w2-r001.zip`。通过有权的中枢入口取得两份原件。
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

旧主仓完整 ZIP、作品、图谱和私有评审资料存于 Drive。工程库保留范围与 SHA-256，详见 `infra/migration_baseline.json`。工程状态是以原状态为依据的最小工作投影。私有评审子树、工作状态扩展和原答仍由中枢保存。

工程库的 GitHub Actions 公共检查只运行可公开验证的代码。原始测试输入从授权 Drive 文件下载，准确文件名及摘要见 `infra/assets.json`。授权中枢可由原正式入口查到访问位置。

维护者审核候选 SHA 后，将两份短效 HTTPS 物化引用临时配置为 `E1_REV11_INPUT_URL` 与 `E1_W2_INPUT_URL`，在受保护的 main 手动触发 `trusted-regression.yml` 并传入该 SHA。工作流从 main 的可信登记装配候选完整运行目录，包含新增、删除、资源及登记依赖；测试、判据和契约来自可信 main。GitHub-hosted runner 中断网容器读取两份按摘要校验的原始输入，运行原 G1–G4及必需模块断言。原档、原输出和内部日志不进入缓存、公开构建产物或公开日志；运行摘要只保留提交、验证器、已验证模块及报告摘要。维护者在运行开始后移除两个临时 secret。未配置两份链接时，可信检查仍从 main 执行必需控制、可信装配及状态授权核验；只有候选改动了必需模块的登记运行源时才强制要求私有历史回放，否则在运行摘要中登记“私有历史回放未运行（运行源未变）”。

## 状态、模块与证据

`infra/migration_baseline.json` 保存初始 D031 迁移事实，保持历史原样。`infra/state_projection.json` 绑定当前正式来源修订、原件摘要与工程投影摘要。公开 G1/G2 检查结构和绑定；可信装配另用 main 的基础状态验证候选迁移。普通代码提交不递增正式修订；正式状态更新须递增修订并保留历史决定、证据及已验收交付。

同一决定下的执行检查点可继续引用已有决定；新 ACCEPTED/REVISION 处置须有新中枢决定。跨快照推进提供有序迁移记录，检查每一步的前置依赖。私有回执只绑定路径和摘要，不要求公开原件。`infra/tests/fixtures/bootstrap/` 固定迁移原字节，仅作历史兼容与合成推进的独立测试输入；不得随正式状态更新刷新。状态及可信装配测试从夹具派生修订、决定与连续迁移，合成样例不构成生产授权。

正式新状态由中枢独立登记授权正文和摘要。仓库维护者把 `E1_STATE_AUTHORIZATION` 写入 Actions Secret，把 `E1_STATE_AUTHORIZATION_SHA256` 写入受控仓库 Variable。记录绑定基础/候选状态和投影摘要、修订、决定及迁移证据；用户所有者（V2）授权另绑定确切候选提交 SHA 与有效期。候选门禁核对确切提交与授权有效期。P1d 的合并时点按 D032 第 7 节执行，合并前复核，合并后记录 GitHub 的 PR head、合并提交与合并时间。超期或无法确认时按 D032 第 6 节保留证据并请用户决定追认或更正。Secret 与摘要 Variable 保存最近一次状态授权，下次状态推进时替换。这两个值仅供可信装配步骤读取，不进入候选运行容器；候选自行填写 authority 或摘要不能批准自身。

模块接入顺序：

1. 在既有 `infra/modules.json` 登记 `source_paths`、模块依赖、冻结契约摘要/条款，以及 `infra/checks/` 下的独立验证入口和必需断言 ID。登记 PR 不包含运行代码变化，按上一可信基线验证；独立审定后才成为下一次验证基线。
2. 提交实现及其资源。运行目录完整取自候选，测试/样例/契约保持可信来源；运行代码不得藏在验证控制目录，未登记的运行文件或资源必须先接入登记。
3. 按可信路径是否在基础或候选任一侧存在选择必需模块，候选 status 不决定跳过；删除实现也会验证并失败。未实现模块明确记为未运行，不计 PASS。
4. 每次集成运行已接入模块的必需断言；上下游兼容行为随对应模块的契约与套件实际接入。工程验证、专业验收和真实效力结论分别登记，沿用 W3→W4→M1→R1 依赖，M1-V2/V1不新增正式任务。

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

E1 采用单人仓库管理与独立中枢审查。main 的分支保护要求通过 Pull Request、两项必需 CI 与审查问题解决，规则同样约束管理员。GitHub 的批准人数为 0，最后推送者审批要求关闭。保留禁止强推和删除 main 的设置。

CTRL-E1-003 在中枢审查记录中对精确候选提交 SHA 出具独立裁决。Codex 合并前核对当前 PR head、审查裁决与远端两项 CI，记录裁决引用。代码变化后重新送审。仓库操作者通过正常 PR 合并接口执行，正式发布授权及标签规则按原登记执行。

`engineering.yml` 的 `E1 Engineering Gate` 与 `E1 Trusted Regression` 是两项独立合并条件。仓库计划必须支持且实际启用 `infra/branch-protection.json` 对应的保护，本库的维护者应在远端读回规则和反例证据。

G5 从 Actions Secret 读取 CTRL-E1-003 正式授权正文，从受控仓库 Variable 读取独立登记的 SHA-256，将授权绑定到 tag、main commit、状态修订、语义、专业验收、实验结果和清单。发布只在受保护 main 上且四个任务已验收时执行，并核对相同 SHA 的 main 工程工作流结果。普通 PR 没有发布权限。当前没有正式发布授权。管理员必须凭正式中枢决定配置授权 Secret 及独立摘要 Variable，另行核对真实冻结记录与提交。中枢批准正式切换前保持 Drive 发布。

发布门禁核对最新 main push 结果，并回读可信状态对应的真实 workflow run，检查工作流、实际目标 SHA、main SHA、事件和完成结果；不以同名 bot 状态代替可信运行。`test_release_gate.py` 以隔离合成记录验证允许/拒绝逻辑，不创建生产授权或标签。R1 实际发布前还须核对受控发布主体的建 tag 权限，再完成真实发布及回读；逻辑正例不等于平台发布闭环。

## 切换及回滚

中枢先审批迁移回执、主仓摘要、Git 提交、权限、门禁实跑和冻结台账，再发布切换决定。发生权限或项目可用性故障时，继续使用已绑定 SHA-256 的 Drive 快照和中枢入口，冻结 GitHub 上的合并和发布。恢复要以最后批准的 Git 对象为源，从新分支提交可逆更正，通过 PR，保留既有提交与失败记录。
