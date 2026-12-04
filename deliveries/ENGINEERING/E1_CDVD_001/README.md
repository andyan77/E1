# E1 契约驱动验证工程交付

工作项：E1_CDVD_001。基础正式修订：24／D031；语义：0.2.0。

本交付落实用户批准的状态迁移、可信候选覆盖、契约—断言—证据绑定三项补全。它是工程基础设施交付；03_STATE.json、正式任务验收、历史失败及正式发布者按原登记保持。

**送审状态：代码已实现，待独立批准与合并。** 状态规则 PR [#2](https://github.com/andyan77/E1/pull/2) 和行为/登记 PR [#3](https://github.com/andyan77/E1/pull/3) 已创建；送审时 main 仍为 `c3fc27389bc8f50d7a24f6d72330ea4d7413b89a`。本交付尚未部署到 main，也未进行正式发布。合并需要非最后推送者的独立批准，随后按序复跑 main 门禁。

## 三个审查单元

1. **状态规则：** 复用现有六状态与依赖；历史前缀不可变；合法检查点、迁移路径及独立授权；当前投影与历史迁移基线分开绑定。
2. **行为与证据：** 扩展既有模块登记，C2六项真实CLI控制；报告绑定确切候选、验证器、条款、断言及输入输出；整份报告有独立摘要锚。
3. **可信装配与发布逻辑：** 按可信范围完整取得候选运行目录；登记先审定、实现后接入；断网容器执行；发布读取真实workflow运行及目标SHA，合成正反例不授予正式发布权。

按依赖顺序审查合并：状态 → 行为/登记 → 可信装配。第一步保留初始快照授权限制；第三步同时启用独立状态授权与公开自洽检查，避免中间版本放松正式状态保护。堆叠PR在前项合并后改为main并重跑对应门禁。

## 验证入口

```bash
python3.10 -B -m unittest discover -s infra/tests -p 'test_*.py' -v
python3.10 -B infra/pipeline.py tree
python3.10 -B infra/pipeline.py restore --assets "$archive_input_dir" --prepared "$prepared" --output "$evidence"
python3.10 -B infra/pipeline.py semantics --prepared "$prepared" --output "$evidence"
python3.10 -B infra/pipeline.py regression --prepared "$prepared" --output "$evidence"
python3.10 -B infra/pipeline.py integration --output "$evidence"
```

提交完整清单后在干净工作树生成提交绑定报告。独立装配入口、正式状态授权及后续模块接入办法见 `infra/OPERATIONS.md`。原输入依 `infra/assets.json` 核验，原始材料与内部回归输出留在授权环境。

实际执行回执按候选SHA单独封存，记录命令、退出码、环境、运行摘要及文件摘要；公共PR和Actions提供相应检查结果。工程通过、待独立合并批准、未来专业任务和正式发布分别登记。

每份回执注明实际验证器 SHA：待审代码的本地新版验证与现有 main 工作流的远端结果分别记录，不将后者记为新版工作流已部署。

## 独立复核修订

本轮针对实际反例修正了：同决定执行检查点误拒；历史JSON整数/浮点/布尔类型篡改；登记先于实现的引导死锁；未登记运行资源错配；运行目录内新增测试造成下一基线失效；改写报告后重算内部摘要自证；发布状态缺少实际workflow和目标SHA绑定。

后续仍按W3闭环、W4、M1-V2/V1、R1推进。未来模块只在实际实现、独立行为验证和专业验收完成后记录相应结果。
