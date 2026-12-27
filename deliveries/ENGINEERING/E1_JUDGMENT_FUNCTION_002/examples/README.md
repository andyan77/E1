# 输入与实际输出

`request.json` 与 `work-a.txt`、`work-b.txt` 是本轮原创的社区维修桌邀请文案原型，完整可读，可直接执行准备：

```bash
python3 ../judge.py prepare request.json --arm C --out /tmp/e1-text-example-001
```

运行该命令的目录应为 `examples/`。它不产生模型答案；本轮已经核对准备成功，尚未取得这份文字原型的原生模型原答，因而没有用手写“示范输出”替代实际输出。

本轮实际输入输出另有完整私有证据：

| 索引 | 内容 |
|---|---|
| `development-002/request.json` | 两个获准既知 W1 题族、语境与约束 |
| `development-002/prepared/<arm>/` | 五种配置的完整冻结提示、原件身份和资源身份 |
| `development-002/answers/<arm>.md` | A/B/C/D/DEV01 宿主实际返回的专业原答 |
| `development-002/host-run-receipts.json` | 每次调用的上下文、模型核证界限与答卷摘要 |
| `development-002/intervention/` | 由 C 答卷推进的事前预测、原生 PDF 改作与对照 |
| `development-002/review/` | 两份先看原件的首判、匿名改作对读、匿名五稿评议及受限映射 |

完整专业原答保持自由文本，未强制改写为统一模板。公开的结果概述见 [VALIDATION.md](../VALIDATION.md)；只凭概述不应开展独立验收，获准评议者应读完整原件与原始证据。
