"""数据库管理模块 — 向后兼容门面类

所有实现细节已拆分到以下 Mixin 模块：
- db_connection.py: 连接管理、重连、事务
- db_schema.py: 建表与迁移
- db_importer.py: 数据导入、提取、打标
- db_diagnosis.py: 诊断结果 CRUD、upsert、通用查询
"""
from src.db_connection import ConnectionMixin, normalize_diagnosis_scenario, with_reconnect  # noqa: F401
from src.db_schema import SchemaMixin
from src.db_importer import ImporterMixin
from src.db_diagnosis import DiagnosisMixin


class DatabaseManager(ConnectionMixin, SchemaMixin, ImporterMixin, DiagnosisMixin):
    """数据库管理器，通过 Mixin 组合连接管理、建表、导入、诊断等职责。"""

    def __init__(self, host, port, user, password, database):
        super().__init__(host, port, user, password, database)
