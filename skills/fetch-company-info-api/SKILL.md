---
name: fetch-company-info-api
description: 当需要通过天眼查接口处理 industry_diagnosis 项目中现有的 data/export 批次文件，并将企业信息写入数据库时使用。
---

# 通过接口获取企业信息

## 概览

使用天眼查接口模式读取 `data/export/` 批次文件，调用接口，并把解析后的企业信息写入 `company_info`。本流程不会运行行业诊断。

## 命令

```bash
cd /home/gawain/projects/industry_diagnosis/03_code/app
conda activate industry_diagnosis
python main.py 4
```

## 前置条件

- `data/export/` 中存在 `.xls` 或 `.xlsx` 批次文件。
- 已配置 `TIANYANCHA_API_TOKEN` 和数据库连接参数。
- 用户已确认天眼查接口余额或调用次数消耗风险。

## 预期输出

- 终端输出天眼查接口解析和入库统计。
- 已处理批次从 `data/export/` 移动到 `data/backup/exported/`。
- `company_info` 中新增或更新企业记录。

## 验证

```bash
find data/export -maxdepth 1 -type f \( -name '*.xls' -o -name '*.xlsx' \) | wc -l
find data/backup/exported -maxdepth 1 -type f | tail
python -m compileall src
```

## 恢复方式

如果接口不可用，切换到手工天眼查路径：运行 `python main.py 3`，把下载报告放入 `data/downloads/`，再运行 `python main.py 5`。

## 常见错误

- 不要把 `3` 和 `4` 放在同一条企业信息获取路径中连续执行。
- 不要认为 `4` 会生成最终报告；后续还需要用 `7` 运行诊断，再用 `8` 导出报告。
