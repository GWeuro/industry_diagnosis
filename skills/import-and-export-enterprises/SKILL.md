---
name: import-and-export-enterprises
description: 当需要导入 industry_diagnosis 标准逗号分隔文件、执行去重、提取企业名称，并生成天眼查上传批次时使用。
---

# 导入并导出企业批次

## 概览

执行第一段处理流程：导入源数据、去重、提取未导出的企业名称，并在 `data/export/` 中生成天眼查上传批次。

## 命令

```bash
cd /home/gawain/projects/industry_diagnosis/03_code/app
conda activate industry_diagnosis
python main.py 2 import_data.csv
```

如需使用其他文件名或路径，可作为第二个参数传入。

## 前置条件

- 标准逗号分隔文件已存在于 `data/`，或传入路径指向有效文件。
- PostgreSQL 可以连接。
- 已安装 `requirements.txt` 中的依赖。

## 行为

- 导入 `commercial_users`。
- 按源数据键去重。
- 提取类似企业的 `用户名`。
- 将 `.xls` 上传批次写入 `data/export/`。
- 写入新批次前，把旧导出文件移动到 `data/backup/exported/`。

如果提取数量低于接口阈值，并且目标是生成上传批次，在询问是否直接调用接口时回答 `n`。

## 验证

```bash
find data/export -maxdepth 1 -type f \( -name '*.xls' -o -name '*.xlsx' \) | sort
python -m compileall src
```

## 常见错误

- 如果需要保留现有 `data/export/` 批次，不要在接口模式前重新运行本流程。
- 如果目标是生成手工上传文件，不要在低数量接口提示中回答 `y`。
