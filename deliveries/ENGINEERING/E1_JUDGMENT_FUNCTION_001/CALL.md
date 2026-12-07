# 原生调用

候选身份 E1-JF-DEV-0.1，正式参考 RC3 语义 0.2.0、E1_RC2 专业标尺与 D017 冻结语义增补。将 KERNEL.md、实际任务及完整作品交给全新模型会话。按需另给 EDITORIAL-RESOURCE.md 或该用途的权威来源和现行专业标尺。任何独立验证仅传当案允许材料，封存答案、历史裁决和映射与候选环境隔离。

一个可使用的原生 CLI 示例在允许输入目录运行。REQUEST.txt 只列实际文件名与业务任务。日志目录须在输入目录之外。

```bash
cd /path/to/approved-case
claude --print --verbose --output-format stream-json --restricted \
  --tools Read --allowedTools Read --permission-mode dontAsk \
  --no-session-persistence --model claude-sonnet-5-5 --effort medium \
  "$(cat REQUEST.txt)" > /path/to/private-results/output.jsonl
```

实际输出位于 CLI result 事件，成功读取记录来自 Read 返回。登记实际模型、会话、正文及资源摘要、实际 inputs/outputs、查看范围及取得的成本。C2 可按既有接口对冻结格式及证据确定性检查，专业原答保持完整，本候选自由文本不直接当作 C2 输入。新基线应核适用域和输出接口，不自动继承 W3 证据。

函数范围、身份与增量验证依[项目契约](../../../02_SEMANTIC_CONTRACT.md#6-专业判断函数模型jf-10)。
