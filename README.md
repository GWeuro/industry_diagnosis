# 行业标签诊断（industry_diagnosis）

企业数据处理流水线：把工商业用户明细 Excel 导入 PostgreSQL 并去重，提取企业名称、按批次导出为天眼查批量查询可上传的 Excel，再把下载回来的天眼查报告解析入库。

当前是命令行交互脚本，第二步（在天眼查网站上传、下载报告）需要人工在浏览器完成；仓库没有自动化测试。

## 目录导航

| 路径 | 内容 |
| --- | --- |
| [`main.py`](main.py) | 交互式入口，提供 4 种运行模式（见下文） |
| [`config/database.py`](config/database.py) | 数据库连接、表名、批次大小（5000）、备份保留天数（90）；优先读取 `.env` |
| [`src/db_manager.py`](src/db_manager.py) | 建库建表、Excel 导入（按“用户名+客户名”去重）、提取企业名称、天眼查数据 Upsert |
| [`src/data_exporter.py`](src/data_exporter.py) | 按批次导出企业名称为 `.xls`（规避天眼查对新版 xlsx 的解析问题） |
| [`src/tianyancha_processor.py`](src/tianyancha_processor.py) | 扫描下载目录中的 ZIP / Excel 报告并解析，处理后移入备份目录，按保留天数清理 |
| [`utils/logger.py`](utils/logger.py) | 控制台 + `logs/` 按日文件日志 |
| [`requirements.txt`](requirements.txt) | 依赖：pandas、openpyxl、psycopg2-binary、xlwt、python-dotenv 等 |

`.idea/` 为 PyCharm 工程配置，与运行无关。

## 环境与配置

需要 Python 3 和可连接的 PostgreSQL。程序启动时会在目标库不存在时自动创建数据库，并创建 `commercial_users`、`company_info` 两张表。

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

在仓库根目录新建 `.env`（已被 `.gitignore` 忽略，不要提交）：

```bash
DB_HOST=<数据库地址>
DB_PORT=5432
DB_USER=<用户名>
DB_PASSWORD=<密码>
DB_NAME=industry_diagnosis
```

未设置的项会回落到 `config/database.py` 中的默认值；请始终显式配置，不要依赖默认地址。

## 运行

```bash
python main.py
```

按提示选择模式：

1. 完整流程：依次执行下面三部分，第二部分完成后按回车继续。
2. 仅第一部分：读取 `data/import_data.xlsx`（不存在时提示输入路径），导入并去重，提取企业名称，导出批次文件到 `data/export/`；旧批次文件移到 `data/backup/exported/`。
3. 仅第二部分：打印天眼查批量查询的人工操作步骤。
4. 仅第三部分：解析 `data/downloads/` 中的报告（ZIP 或 Excel，表头在第 2 行），Upsert 到 `company_info`；处理过的文件移到 `data/processed_backup/`。

> 注意：`main.py` 的提示文字中个别目录名（如 `企业数据/`、`data/data/downloads/`、`data/backup/processed/`）与代码实际使用的目录不一致，以上表为准。

导入的源 Excel 需包含 `用户名`、`客户名` 列，其余可识别列为 `地市`、`区县`、`供电所`、`行业代码`、`行业名称` 以及包含“信用代码”或“执照”的列。

## 验证

仓库没有测试用例。修改后可先做语法检查：

```bash
python -m py_compile main.py config/*.py src/*.py utils/*.py
```

完整流程需要真实数据库和天眼查账号，请使用测试库验证。

## 数据安全

`data/`、`*.xlsx`、`*.xls`、`*.csv`、`*.zip`、`logs/` 和 `.env` 均已被 `.gitignore` 忽略。企业名单、天眼查报告和数据库凭据不得提交到仓库。
