---
name: fetch-company-info-manual
description: 当需要在 industry_diagnosis 项目中使用天眼查网页手工上传、下载报告，并解析报告写入 company_info 时使用。
---

# 手工获取企业信息

## 概览

当接口不可用，或需要使用天眼查手工批量报告时，使用本路径。模式 `3` 只打印操作指引；模式 `5` 解析下载报告、写入企业信息，并启动行业诊断。

## 命令

```bash
cd /home/gawain/projects/industry_diagnosis/03_code/app
conda activate industry_diagnosis
python main.py 3
```

在 `https://www.tianyancha.com/usercenter/report` 上传 `data/export/` 中的文件，然后把压缩包或表格下载报告放入 `data/downloads/`。

```bash
python main.py 5
```

诊断完成后执行：

```bash
python main.py 8
```

## 前置条件

- `data/export/` 中存在待上传批次。
- 下载报告直接放在 `data/downloads/` 下。
- PostgreSQL 和诊断后端可用。

## 预期输出

- 模式 `5` 解析报告，按 `原文件导入名称` 去重，写入 `company_info`，移动已处理文件到备份目录，并运行行业诊断。
- 报告导出生成 `data/reports/行业标签诊断报告_*.xlsx`。

## 验证

```bash
find data/downloads -maxdepth 1 -type f \( -name '*.zip' -o -name '*.xls' -o -name '*.xlsx' \) | sort
find data/backup/processed -maxdepth 1 -type f | sort
find data/reports -maxdepth 1 -name '行业标签诊断报告_*.xlsx' | sort
```

## 常见错误

- 不要在手工路径中运行模式 `4`；它会调用接口并消耗余额。
- 如果诊断暂停，修复后端后用 `python main.py 7` 续跑。
