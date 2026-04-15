"""
数据库配置模块
优先从 .env 文件读取配置，增强安全性
"""
import os
from dotenv import load_dotenv

# 加载 .env 文件（如果在项目根目录存在的话）
load_dotenv()

# PostgreSQL 数据库配置 (优先取环境变量，取不到则用默认值)
DB_HOST = os.getenv("DB_HOST", "172.31.179.228")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "postgres")
# 密码默认留空，强制建议使用 .env 配置
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "industry_diagnosis")

# 数据库连接URL (用于 SQLAlchemy 等)
DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

# 数据表名称
TABLE_COMMERCIAL_USERS = "commercial_users"  # 工商业用户明细表
TABLE_COMPANY_INFO = "company_info"          # 天眼查企业详细信息表

# 批量导出配置
BATCH_SIZE = 5000  # 每批次导出的企业数量

# 文件备份配置
BACKUP_RETENTION_DAYS = 90  # 备份文件保留天数 (默认3个月，可自定义)

# 天眼查 API 自动处理阈值
# 低于此数量：模式1自动调API（不询问）；模式2询问是否用API
# 高于此数量：模式1询问是否调API；模式2直接导出文件（不询问）
API_AUTO_THRESHOLD = 100

# 行业诊断配置
FUZZY_THRESHOLD = 85        # 字符串相似度阈值：>=此值直接判定为"正确"
LLM_TIMEOUT     = 30        # LLM 单次调用超时（秒）
# OLLAMA_URL      = "http://localhost:11434"
# OLLAMA_MODEL    = "qwen3.5:9b"

# Excel 文件路径（相对于项目根目录）
GB_EXCEL_PATH   = "data/国民经济行业分类表.xlsx"
SG_EXCEL_PATH   = "data/行业分类及行业代码.xlsx"
REPORT_DIR      = "data/reports"
