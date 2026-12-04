# E1 工程仓接续

当前工程投影来自 E1 RC3 Revision 24／D031。正式发布基线仍由 CTRL-E1-003 在 Drive 管理。W3 状态为 REVISION，W4 尚未启动。工程提交使用任务分支和 PR，CTRL-E1-003 审核验收。新窗口先读根目录 AGENTS、状态、语义契约与任务依赖，再按 D028 分工执行。GPT 负责专业研发及验收，Claude Code 实现，Codex 独立验证。历史原件从冻结 Drive 包恢复。

## 本地实跑

1. 在 Linux/WSL 执行 `git clone https://github.com/andyan77/E1.git`。WSL 建议放在 Linux 文件系统。
2. 通过有权的 Drive 账户下载 `infra/assets.json` 登记的两份固定历史输入到仓库外目录。文件名分别为 `revision11.zip`、`w2-r001.zip`。通过有权的中枢入口取得两份原件。
3. 在工程仓根目录执行如下入口。输出和恢复目录应位于仓库外，prepared 应为新目录。

```bash
python3 -B infra/pipeline.py tree
python3 -B infra/pipeline.py restore --assets "$archive_input_dir" --prepared "$prepared" --output "$evidence"
python3 -B infra/pipeline.py semantics --prepared "$prepared" --output "$evidence"
python3 -B infra/pipeline.py regression --prepared "$prepared" --output "$evidence"
python3 -B infra/pipeline.py integration --output "$evidence"
```

固定回归环境为 Python 3.10。准备入口核验原 ZIP、W2 清单、RC2.7 外层及内层摘要，并调用原 Revision 11 接续检查。保留全部原断言。正常工程提交暂存明确文件后运行 `python3 -B infra/pipeline.py manifest` 并暂存清单。受保护状态投影按后续正式修订更新。未来模块采用 `infra/modules.json` 的独立入口，在对应任务获批并真实实现后接入；独立测试使用 `integration --module <id>`。

本阶段（PR #3）先冻结契约登记与独立验证框架；新的 `integration` 接线随 PR #4 的可信装配一起启用，此前保留现有归档 G4 入口。

## 资产恢复与持续运行

旧主仓完整 ZIP、作品、图谱和私有评审资料存于 Drive。工程库保留范围与 SHA-256，详见 `infra/migration_baseline.json`。工程状态是以原状态为依据的最小工作投影。私有评审子树、工作状态扩展和原答仍由中枢保存。

工程库的 GitHub Actions 公共检查只运行可公开验证的代码。原始测试输入从授权 Drive 文件下载，准确文件名及摘要见 `infra/assets.json`。授权中枢可由原正式入口查到访问位置。

维护者审核候选 SHA 后，将两份短效 HTTPS 物化引用临时配置为 `E1_REV11_INPUT_URL` 与 `E1_W2_INPUT_URL`，在受保护的 main 手动触发 `trusted-regression.yml` 并传入该 SHA。工作流只将该候选的 C2 模块源文件接入受信任的原测试代码。GitHub-hosted runner 中断网容器读取两份按摘要校验的原始输入，运行原 G1–G4。日志仅输出固定汇总，原档和内部结果不进入缓存、公开构建产物或公开日志。维护者在运行开始后移除两个临时 secret。未取得授权链接时，受信任检查会拒绝运行。

## 合并与发布

E1 采用单人仓库管理与独立中枢审查。main 的分支保护要求通过 Pull Request、两项必需 CI 与审查问题解决，规则同样约束管理员。GitHub 的批准人数为 0，最后推送者审批要求关闭。保留禁止强推和删除 main 的设置。

CTRL-E1-003 在中枢审查记录中对精确候选提交 SHA 出具独立裁决。Codex 合并前核对当前 PR head、审查裁决与远端两项 CI，记录裁决引用。代码变化后重新送审。仓库操作者通过正常 PR 合并接口执行，正式发布授权及标签规则按原登记执行。

`engineering.yml` 的 `E1 Engineering Gate` 与 `E1 Trusted Regression` 是两项独立合并条件。仓库计划必须支持且实际启用 `infra/branch-protection.json` 对应的保护，本库的维护者应在远端读回规则和反例证据。

G5 从受控仓库变量读取 CTRL-E1-003 正式授权及其独立登记的 SHA-256，将授权绑定到 tag、main commit、状态修订、语义、专业验收、实验结果和清单。发布只在受保护 main 上且四个任务已验收时执行，并核对相同 SHA 的 main 工程工作流结果。普通 PR 没有发布权限。当前不设置任何正式授权变量。管理员必须凭正式中枢决定配置该变量，另行核对真实冻结记录与提交。中枢批准正式切换前保持 Drive 发布。

如当前计划无法启用规则，仓库管理员需升级支持私有仓库保护的方案后应用并重验。失败的 Actions 检查在无规则时仅提供可见证据。不要尝试可能成功合入正式分支的负例。

## 切换及回滚

中枢先审批迁移回执、主仓摘要、Git 提交、权限、门禁实跑和冻结台账，再发布切换决定。发生权限或项目可用性故障时，继续使用已绑定 SHA-256 的 Drive 快照和中枢入口，冻结 GitHub 上的合并和发布。恢复要以最后批准的 Git 对象为源，从新分支提交可逆更正，通过 PR，保留既有提交与失败记录。
