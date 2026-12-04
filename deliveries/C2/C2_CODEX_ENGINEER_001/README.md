# CTRL-E1-001 C2 工程送审

窗口 03，CODEX_ENGINEER。基础修订 11，D017，语义 0.2.0，扩展 E1_RC3_EXTENSION_1.0.1，专业标尺 E1_RC2。

从本目录运行 Python 3.10 或 3.12 标准库接口。

```text
python -B -m rc3 examples/same_grade.json
```

原始输入为修订 11 主仓 ZIP 与冻结索引中的 R_001 原包。主仓内含 R_002 原包。以下命令将全部输入恢复到新目录并逐项核对。路径可使用绝对路径。

```text
python -X utf8 -B tests/prepare_inputs.py --master-zip REV11.zip --w2-r001-zip W2_WEB_AUTHOR_02_R_001.zip --output fresh
python -X utf8 -B fresh/master/tools/verify_handoff.py --root fresh/master --output fresh/handoff.json
python -X utf8 -B tests/replay.py --master fresh/master --w2-root fresh/w2 --calibration fresh/baseline/校准材料 --output fresh/results
```

在 WSL2 Ubuntu 22.04 / Python 3.10 下运行继承验收。验收路径应当为空。pytest 和网络请求均无需安装或配置。

```text
python3 -X utf8 -B tests/check_inherited.py --calibration fresh/baseline/校准材料 --output fresh/inherited
python3 -X utf8 -B tests/check_boundaries.py --w2-root fresh/w2 --calibration fresh/baseline/校准材料 --budget-base fresh/inherited/results/independent_adversarial/patched/IR27_ACTUAL_DECLINE/input.json --output fresh/boundaries
```

预算复验可在 Windows 原生执行，使用本交付的 evidence/budget_base.json 作为已绑定输入。RC2.7 Windows 原生回归的历史故障及 C2 包装器传播行为见 ENGINEERING_REPORT.md。

- [接口契约](INTERFACE.md)
- [迁移说明](MIGRATION.md)
- [工程报告](ENGINEERING_REPORT.md)
- [任务回执](receipt.json)

