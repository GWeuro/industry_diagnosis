---
name: prepare-import-data
description: 当需要把非标准的 industry_diagnosis 导入表格或逗号分隔文件转换成项目标准导入文件，再继续导入导出流程时使用。
---

# 准备导入数据

## 概览

把非标准源文件转换为 `python main.py 2` 所需的标准逗号分隔文件。如果输入文件已经是 `data/` 中有效的标准逗号分隔文件，则跳过本流程。

## 命令

```bash
cd /home/gawain/projects/industry_diagnosis/03_code/app
conda activate industry_diagnosis
python main.py 9
```

按提示输入 `data/` 下的文件名或绝对路径。

## 前置条件

- 源文件存在且可读取。
- 数据库配置可用；`main.py` 会在处理模式前初始化数据库。
- 标准字段为 `地市, 区县, 供电所, 用户名, 客户名, 行业代码, 行业名称, 统一社会信用代码_营业执照编码`。

## 预期输出

转换器会在输入文件旁写出 `transformed_<源文件>.csv`，并打印输出路径。后续在 `python main.py 2` 中使用该文件名。

## 验证

```bash
ls -lh data/transformed_*.csv
head -n 1 data/transformed_*.csv
```

如果存在测试，运行：

```bash
python -m unittest tests/test_data_transformer.py
```

## 常见错误

- 不要在每次流程中都运行 `9`；它是可选步骤。
- 除预期转换输出外，不要编辑 `data/` 下的业务数据。
