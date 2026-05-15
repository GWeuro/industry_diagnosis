---
name: export-diagnosis-report
description: 当需要基于现有数据库结果导出行业诊断表格报告，且不重新导入数据、不重新获取天眼查信息、不重新运行诊断时使用。
---

# 导出诊断报告

## 概览

从当前数据库状态生成最终表格报告。本流程不会导入数据、获取天眼查信息或运行行业诊断。

## 命令

```bash
cd /home/gawain/projects/industry_diagnosis/03_code/app
conda activate industry_diagnosis
python main.py 8
```

## 前置条件

- PostgreSQL 可以连接。
- `company_info` 和 `commercial_users` 已存在。
- 诊断字段中已经包含用户希望导出的结果。

## 预期输出

`data/reports/行业标签诊断报告_YYYYMMDD_HHMMSS.xlsx`

工作簿应包含以下工作表：

- `诊断汇总`
- `疑似错误明细`
- `全量诊断结果`

## 验证

```bash
ls -lt data/reports/行业标签诊断报告_*.xlsx | head -1
```

## 常见错误

- 不要把本流程表述为“刚刚完成诊断”的证明；它只导出当前数据库内容。
- 如果报告内容过旧，先运行 `python main.py 7`，或在用户确认后运行全量重跑 `python main.py 6`。
