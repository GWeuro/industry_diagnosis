---
name: run-industry-diagnosis
description: 当需要对 company_info 运行或续跑 industry_diagnosis 行业诊断，并在安全续跑与全量重跑之间选择时使用。
---

# 运行行业诊断

## 概览

在安全续跑和全量重跑之间做选择。除非用户明确需要重新计算所有既有诊断结论，否则默认使用续跑。

## 命令

安全续跑：

```bash
cd /home/gawain/projects/industry_diagnosis/03_code/app
conda activate industry_diagnosis
python main.py 7
```

全量重跑：

```bash
python main.py 6
```

## 选择依据

| 意图 | 模式 | 风险 |
|---|---:|---|
| 继续未完成或中断的诊断 | `7` | 不清空旧结果。 |
| 按变更后的规则重算全部企业 | `6` | 重算前会清空旧诊断结果字段。 |

## 前置条件

- `company_info` 中已有企业记录。
- PostgreSQL 可以连接。
- 需要大模型判断时，本地或远程 LLM 后端可用。

## 模式 6 风险提示

运行模式 `6` 前，必须告诉用户它会清空 `company_info` 中已有的诊断结果字段。它不会删除企业基础信息或天眼查行业数据。

如果用户希望避免丢失审计上下文，先保留当前结果：

```bash
python main.py 8
```

确认旧报告已出现在 `data/reports/` 后，再运行 `6`。用户只想继续未完成任务时使用 `7`；只有需要按新规则重算已诊断记录时才使用 `6`。

表格报告只能保留审计查看上下文。如果用户需要数据库回滚或行级历史审计，运行模式 `6` 前必须先做数据库备份或复制审计表。

## 验证

```bash
python main.py 8
find data/reports -maxdepth 1 -name '行业标签诊断报告_*.xlsx' | sort
```

## 恢复方式

诊断流水线会逐条写入结果。如果暂停或失败，修复依赖后重新运行 `python main.py 7`。
