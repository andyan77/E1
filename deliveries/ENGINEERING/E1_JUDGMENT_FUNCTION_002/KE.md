# 动态 KE 消费

E1 复用 KE 已有接口，不内置知识库、领域专用检索器或新的装配平台。调用者依据实际任务，通过现有 `catalog/search/read/relations/activate/select` 取得完整原子、必要上下文和获准关系，再由 `KE-CONSUME-2` 生成本次消费文件。把输出 `supply.json` 的实际路径、版本和 SHA 登记到 `resources` 即可进入 E1。

## 本轮已实际执行的版本

| 项 | 冻结身份 |
|---|---|
| B043 三包提交 | `4d6bbe37fb33e1a1ea36fdcb0a374e2d67c4c198` |
| source.zip SHA-256 | `ce0b05d689737a28a0a0f1fc5cc3a70a4e59da346dcd5e2668a41150478ff839` |
| roles.zip SHA-256 | `8fa75b4cd877e91b71bc521b156718ce7326502e2a9287c6def54cb3b61ede31` |
| 正式消费代码提交 | `ba9d56a53ab2ca747d035d573db07c90e4bbb6d6` |
| 入口 | `tools/mcdm-use/ke_consume.py` |
| reviewed relation delta SHA-256 | `49fbbedc2acfbdba3ce871ed7179403c9249a12ddb2c867a09dbe80c285f7f22` |

三包同源及 967 个原子的字节身份已核对；正式接口的 7 个代码文件与 Git blob 一致。实际执行成功返回隔离消费包，保留 `activation-record.json` 与 `supply.json`。原生恢复内部所需的创作者角色没有作为 E1 的评价者内核装载。

本轮固定知识对照使用 AC-008、AC-026、PJ-007、PJ-021 的完整文本及接口规定的必要上下文，选读文件为：

```json
{
  "source_sha256": "ce0b05d689737a28a0a0f1fc5cc3a70a4e59da346dcd5e2668a41150478ff839",
  "seeds": ["AC-008", "AC-026", "PJ-007", "PJ-021"],
  "groups": []
}
```

在具有获准 KE 原包及正式接口的环境执行：

```bash
python3 tools/mcdm-use/ke_consume.py consume \
  --source /approved/source.zip \
  --source-sha256 ce0b05d689737a28a0a0f1fc5cc3a70a4e59da346dcd5e2668a41150478ff839 \
  --roles /approved/roles.zip \
  --roles-sha256 8fa75b4cd877e91b71bc521b156718ce7326502e2a9287c6def54cb3b61ede31 \
  --selection /private/selection.json \
  --no-joint \
  --reviewed-relation-delta /approved/reviewed-relations-v2.1.json \
  --reviewed-relation-sha256 49fbbedc2acfbdba3ce871ed7179403c9249a12ddb2c867a09dbe80c285f7f22 \
  --output /private/ke-fixed.zip
```

此调用已执行，输出消费包 SHA 为 `d3310f826d3803f97311338aa2f27e2899d3778912520c20f7af51d51c7d7640`，`supply.json` 为 **23,603 字节**，SHA 为 `3117a86ba425d1bf128648b75ff8ff37a6466cbbafe069bd11a33f5c62a6ea31`。B/D 准备目录中的资源与此逐字节相同。

`--no-joint` 关闭默认历史研究目录；源内的必要上下文仍由正式接口处理。不得用发现目录中的关系替代获准投影，不能无记录地混入后续 main 修订。预算不足时沿 KE 原接口报错，不自行摘要或截断后声称完整消费。

## 更新与验证范围

换任务可重新选择 R，更新知识版本可重新冻结实际供给；都不要求重写 K。某个来源被装载、被答案采用、相对基线产生业务价值，是三个不同结论。本轮已完成正式接口的一次实际消费，B/D 准备目录中的固定供给逐字节一致；**没有核证模型自主动态选读、远程知识边际增益、全部知识效力或 G5 接入**。

专业资源保持私有。公共 E1 只保存接口、身份和原创抽象，不复制 KE 原文。完整知识输入与激活回执在私有开发证据包中提供给获准审查者。
