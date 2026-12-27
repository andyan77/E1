# DEV-0.2 调用接口

`KERNEL.md` 是可直接加载的完整专业判断原文。`judge.py` 只准备实际输入、调用已有 Codex CLI 并保存原答；不替模型判断，不生成专业分数，不改变 C2 或正式项目状态。Python 3.10 及以上即可运行准备和本地控制；原生调用另需已获准、已认证的 Codex CLI。

## 输入

一个 `E1_J_INPUT_1` JSON 文件容纳自由形式的 `x` 与 `c`。`x` 可描述单件、配对、系列、整案、局部或系统；文件原件用 `materials` 显式列出。不要把对照答案、盲评映射或不获准原件放进该目录。

```json
{
  "schema": "E1_J_INPUT_1",
  "semantic_version": "0.2.0",
  "task_id": "G1.2-DEVELOPMENT",
  "family_id": "an-authorized-development-family",
  "material_version": "1",
  "x": {"scope": "PAIR", "works": ["work-a", "work-b"]},
  "c": {"task": "在所给用途下比较两件作品，说明决定性取舍。", "constraints": []},
  "materials": [
    {"id": "work-a", "path": "a.jpg", "stage": "ACTUAL"},
    {"id": "work-b", "path": "b.jpg", "stage": "ACTUAL"}
  ],
  "resources": [
    {"id": "ke-selection", "path": "approved-resource.txt", "version": "caller-pinned", "source": "authorized KE output"}
  ]
}
```

路径相对请求文件，也接受调用者明确列出的绝对路径。可选 `sha256` 校验预先冻结的字节。每份材料和资源都在准备时计算摘要并复制到独立目录。支持 UTF-8 文本及原生 PNG/JPEG/WebP；音频、视频和其他未支持媒介需由有能力的原生宿主直接调用内核。替代视图应如实标明证据阶段和查看条件，不能拿静帧或转写冒充完整音画。

## 准备与执行

```bash
python3 judge.py prepare /authorized/request.json --arm D --out /private/run-001
python3 judge.py run /private/run-001 --timeout 180
```

`prepare` 不调用模型。`run` 校验冻结字节后，向新 Codex 会话的 stdin 提交原文，并以 `--image` 传入实际图片；工作目录只含本次准备的输入。CLI 使用 `--ephemeral --sandbox read-only --skip-git-repo-check --json`。可用 `--model <获准模型标识>` 和 `--effort <获准档位>` 明确请求；省略时沿 CLI 当前配置。请求身份与原生事件中可观察身份分别保存，模型自报不作身份依据。

只读模式限制写入，不构成对所有宿主上下文或文件读取的独立安全隔离证明。正式盲评须继续使用项目现有受控子包及合格宿主。运行前还应核查该宿主的实际指令、工具、模型、资源和成本条件；本封装不替换其认证、权限或正式交审入口。

| 参数 | 实际供给 |
|---|---|
| `--arm A` | 相同任务、作品与公共调用要求；无 E1 内核、无额外知识 |
| `--arm B` | A 加 `resources` 的冻结完整字节 |
| `--arm C` | A 加 DEV-0.2 完整内核 |
| `--arm D` | C 加与 B 相同的冻结资源 |
| `--arm DEV01` | A 加历史 DEV-0.1 原内核；不自动加入其可选编辑资源 |

所有臂使用同一请求文件。B/D 的资源顺序、内容、版本和供给条件必须相同；动态选读另行验证。原 DEV-0.1 首次运行含可选编辑资源，该历史运行与这里的“旧内核、无增量资源”版本比较条件分别保留。对照标签仅存在技术回执，不额外写入模型输入。A/B 的公共要求保留完整专业任务，不删减原生模型的推理机会。

`--kernel /path/KERNEL.md` 只用于 C/D 明确冻结的内核候选；未指定时读取本目录内核。修改内核或运行器后重新准备到新目录。旧运行和旧内核原文保留，可重新选择 `DEV01` 形成恢复对照。

## KE 消费

由调用者先使用获准 KE 发行入口选取所需完整资源，再把本次实际输出文件登记到 `resources`。E1 不复制 KE 知识库，也不另建检索器。资源更新不要求修改 K；对照时固定实际输入，动态选读的查询、供给、成本和结果另存真实证据。知识被提供、被模型实际采用、产生专业增益是不同结论。

## 结果、失败与兼容

每次准备保存 `prepared.json` 和输入原字节；每次调用保存 `started.json`、`events.jsonl`、`stderr.txt`、末轮原答 `answer.md` 和 `run.json`。末轮未完成时保留其部分答复并标记失败，先前轮的完成记录不补作本轮完成。全部中间消息保留在事件原文，不拼进最终专业答复。回执记录输入/输出摘要、实际命令、可执行文件摘要、时间、原生事件中的会话/模型/用量，以及未知成本。可执行文件摘要若无法读取则为 `null`，在 `executable_sha256_error` 留下原因，仍保存实际运行回执。美元总成本缺证时为 `null`，不填零。已有目录不能覆盖；失败重试新建运行目录。超时或键盘中断终止本次进程组，保存部分事件和失败回执。

`transport_result=PASS` 要求 CLI 成功退出，末轮具有开始、自身答复及完成事件，且没有运行错误。文件传入不证明其内容被正确感知，原生调用不证明专业效力；观察、专业质量、知识增益与独立验收继续按实际证据核证。`observed_models/native_metadata` 保存 CLI thread/session 的启动观测，`cli_model_headers` 单列其配置头。两者都不绑定实际响应身份，答复中的模型自报也不能核证身份。当前适配器没有可核证的响应模型字段，`model_identity_result` 一律保持 `NOT_VERIFIED`；需要的身份结论由独立原生证据另行核证。

原答为自由文本。需要 C2 的 `professional_record`、`evaluate_case` 或其他机器入口时，消费者按现行 C2 接口提供具有真实来源的记录；封装不自动翻译、补造或重算评分。现有语义 0.2.0、0–3/U/NA、同档比较及 S01–S12/A01–A09 保持原定义。

本候选尚未登记为可信 main 的运行模块；本地控制通过不能替代既有“先登记、独立审定、再接实现”的可信装配程序。

```bash
python3 -B -m unittest discover -s tests -v
```

这些控制检验输入字节、对照供给、失败留存和技术身份边界。测试中的合成图片字节及模拟进程仅为工程夹具，不计专业判断或真实模型调用。
