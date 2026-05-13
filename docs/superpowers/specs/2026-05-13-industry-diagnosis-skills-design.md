# 行业诊断流程 Skills 拆分设计

## 背景

当前应用通过 `menu.sh` 调用 `python main.py <mode>` 执行业务流程。菜单中的 `1-9` 并不是一条固定线性流水线，其中 `3/5` 是天眼查手工路径，`4` 是天眼查 API 路径，`6/7` 是诊断重跑策略，`8` 是报告导出收尾步骤。

本设计目标是把现有全流程拆成多个 Codex 可调用的本地 skills，同时保持现有菜单命令和 Python 入口可继续使用。后续如需优化代码结构，可在不改变业务语义的前提下把 `main.py` 中的流程分发拆成更清晰的内部模块。

## 推荐主流程

标准流程不应固定执行 `9 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8`，而应按路径选择：

1. API 路径：`9 -> 2 -> 4 -> 7 -> 8`
2. 手工路径：`9 -> 2 -> 3 -> 5 -> 8`
3. 全量重跑：已有企业详情数据后执行 `6 -> 8`
4. 断点续跑：已有企业详情数据后执行 `7 -> 8`

`9` 仅在原始导入文件不是标准 CSV 时需要执行。若导入文件已经符合 `data/import_data.csv` 格式，可直接从 `2` 开始。

## Skills 拆分

### `prepare-import-data`

对应菜单模式 `9`，负责把任意支持格式的原始导入文件转换为标准 CSV。

- 前置条件：用户已将待转换文件放入 `data/`，或提供可访问的文件路径。
- 主要命令：`python main.py 9`
- 交付物：标准化后的 CSV 文件路径。
- 验证方式：终端输出转换成功，且目标 CSV 文件存在。

### `import-and-export-enterprises`

对应菜单模式 `2`，负责导入源数据、数据库去重、提取待查企业名称，并生成 `data/export/` 批次文件。

- 前置条件：标准导入文件存在，PostgreSQL 配置可用。
- 主要命令：`python main.py 2`
- 交付物：入库统计、待查企业数量、导出批次文件。
- 验证方式：终端输出入库统计，`data/export/` 下出现本批次文件，或明确提示无新的待查企业。

### `fetch-company-info-api`

对应菜单模式 `4`，负责读取 `data/export/` 批次文件，调用天眼查 API，解析企业详情并写入 `company_info`。

- 前置条件：`data/export/` 中存在待处理批次，API 配置可用且用户确认余额消耗风险。
- 主要命令：`python main.py 4`
- 交付物：API 解析结果和入库统计。
- 验证方式：终端输出 API 数据入库统计，已处理企业被标记为已导出。

### `fetch-company-info-manual`

组合菜单模式 `3` 和 `5`，负责手工网页上传指引、下载报告检查、报告解析入库，并继续行业诊断。

- 前置条件：`data/export/` 中存在待上传批次；用户能访问天眼查批量查询页面。
- 主要命令：先执行 `python main.py 3`，用户完成网页下载后执行 `python main.py 5`。
- 交付物：手工报告解析结果、企业详情入库统计、诊断流水线执行结果。
- 验证方式：`data/downloads/` 中存在下载报告，模式 `5` 输出解析数量和入库统计。

### `run-industry-diagnosis`

对应菜单模式 `6` 和 `7`，负责行业诊断全量重跑或断点续跑。

- 前置条件：`company_info` 中已有企业详情数据。
- 主要命令：全量重跑使用 `python main.py 6`；断点续跑使用 `python main.py 7`。
- 交付物：诊断结果字段写回数据库。
- 验证方式：终端输出诊断进度，完成后数据库中待诊断记录减少或清零。
- 风险控制：模式 `6` 会清空旧诊断结果字段，skill 必须要求用户确认；模式 `7` 不清空旧结果。

### `export-diagnosis-report`

对应菜单模式 `8`，负责从数据库导出行业标签 Excel 诊断报告。

- 前置条件：数据库中已有诊断结果。
- 主要命令：`python main.py 8`
- 交付物：`data/reports/行业标签诊断报告_*.xlsx`
- 验证方式：终端输出报告路径，且目标 Excel 文件存在。

### `run-industry-diagnosis-workflow`

总控 skill，负责根据当前输入文件、企业数量、天眼查处理方式和诊断策略串联上面的子 skills。

- API 推荐路径：`prepare-import-data` 可选，随后执行 `import-and-export-enterprises`、`fetch-company-info-api`、`run-industry-diagnosis` 的续跑模式、`export-diagnosis-report`。
- 手工推荐路径：`prepare-import-data` 可选，随后执行 `import-and-export-enterprises`、`fetch-company-info-manual`、`export-diagnosis-report`。
- 全量重跑路径：执行 `run-industry-diagnosis` 的全量模式，随后执行 `export-diagnosis-report`。

## 代码结构优化建议

第一阶段只创建 Codex skills，不改变运行入口，降低风险。

第二阶段可把 `main.py` 中的模式处理拆到独立流程模块，例如 `src/workflows/`，但保留 `python main.py <mode>` 和 `menu.sh` 的现有调用方式。这样 skill 文档可以继续引用稳定命令，代码内部也更容易测试。

第三阶段可为 `menu.sh` 增加更贴近业务路径的组合菜单，例如“API 全流程”“手工全流程”“全量重跑并导出报告”，但不删除现有 `1-9` 菜单项。

## 错误处理原则

每个 skill 都应先检查前置条件，再执行命令。涉及数据库、API 余额、清空旧诊断结果、移动或备份文件的步骤，必须在执行前说明影响。失败时保留原始终端输出中的关键错误，并给出下一步可恢复动作，例如补齐文件、检查数据库连接、续跑模式 `7` 或重新执行报告导出。

## 测试与验收

设计文档阶段的验收是确认 skills 边界、菜单映射和路径选择正确。实现阶段每个 skill 至少需要覆盖以下可观察结果：

1. skill 描述能准确触发对应业务流程。
2. skill 明确前置条件、命令、交付物和验证方式。
3. 总控 skill 不把 `3` 和 `4` 串成固定连续步骤。
4. 总控 skill 明确 `6` 是高风险全量重跑，`7` 是默认续跑。
5. 现有命令 `python main.py 2/3/4/5/6/7/8/9` 和 `menu.sh` 仍可使用。
