"""数据库建表与模式迁移 Mixin。"""
from src.db_connection import with_reconnect
from utils.logger import setup_logger

logger = setup_logger("db_manager")


class SchemaMixin:
    """建表、补列、建索引等 DDL 操作。"""

    @with_reconnect
    def create_commercial_users_table(self, table_name):
        """建表 + 兼容旧表补列，每步独立事务互不影响"""
        try:
            self.cursor.execute(f"""
                CREATE TABLE IF NOT EXISTS {table_name} (
                    id SERIAL PRIMARY KEY,
                    "地市" TEXT,
                    "区县" TEXT,
                    "供电所" TEXT,
                    "用户名" TEXT,
                    "客户名" TEXT,
                    "行业代码" TEXT,
                    "行业名称" TEXT,
                    "统一社会信用代码_营业执照编码" TEXT,
                    "已导出" BOOLEAN DEFAULT FALSE,
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    deactivated_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE("用户名", "客户名")
                )
            """)
            self.conn.commit()
            logger.info(f"✓ 表 {table_name} 已就绪")
        except Exception as e:
            self._safe_rollback()
            logger.error(f"✗ 创建 {table_name} 失败: {e}")
            raise

        # 兼容旧表补列（独立事务）
        try:
            self.cursor.execute(
                f'ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS "已导出" BOOLEAN DEFAULT FALSE'
            )
            self.conn.commit()
        except Exception as e:
            self._safe_rollback()
            logger.warning(f"补充 已导出 列跳过（可能已存在）: {e}")

        try:
            self.cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE"
            )
            self.cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS deactivated_at TIMESTAMP"
            )
            self.conn.commit()

            # 旧表可能由人工补过空值列；分批回填，避免一次 UPDATE 锁住整张表。
            while True:
                self.cursor.execute(f"""
                    UPDATE {table_name}
                    SET is_active = TRUE
                    WHERE ctid IN (
                        SELECT ctid FROM {table_name}
                        WHERE is_active IS NULL
                        LIMIT 1000
                    )
                """)
                if self.cursor.rowcount == 0:
                    self.conn.commit()
                    break
                self.conn.commit()

            # SET NOT NULL 仍需要短暂 DDL 锁；限制等待时间，避免在业务写入繁忙时静默长等。
            self.cursor.execute("SET LOCAL lock_timeout = '5s'")
            self.cursor.execute(f"ALTER TABLE {table_name} ALTER COLUMN is_active SET DEFAULT TRUE")
            self.cursor.execute(f"ALTER TABLE {table_name} ALTER COLUMN is_active SET NOT NULL")
            self.conn.commit()

            self.cursor.execute("SET LOCAL lock_timeout = '5s'")
            self.cursor.execute(f"""
                CREATE INDEX IF NOT EXISTS idx_{table_name}_active_username
                ON {table_name}("用户名")
                WHERE is_active = TRUE
            """)
            self.conn.commit()
        except Exception as e:
            self._safe_rollback()
            logger.error(f"补充活跃范围字段或索引失败，停止启动: {e}")
            raise

    @with_reconnect
    def create_company_info_table(self, table_name):
        """建表与索引全部拆成独立 execute"""
        try:
            self.cursor.execute(f"""
                CREATE TABLE IF NOT EXISTS {table_name} (
                    id SERIAL PRIMARY KEY,
                    "原文件导入名称" TEXT,
                    "系统匹配企业名称" TEXT,
                    "登记状态" TEXT,
                    "统一社会信用代码" TEXT,
                    "法定代表人" TEXT,
                    "成立日期" TEXT,
                    "核准日期" TEXT,
                    "注册资本" TEXT,
                    "实缴资本" TEXT,
                    "电话" TEXT,
                    "更多电话" TEXT,
                    "所属省份" TEXT,
                    "所属城市" TEXT,
                    "所属区县" TEXT,
                    "企业地址" TEXT,
                    "通信地址" TEXT,
                    "邮箱" TEXT,
                    "更多邮箱" TEXT,
                    "登记机关" TEXT,
                    "企业(机构)类型" TEXT,
                    "纳税人资质" TEXT,
                    "纳税人识别号" TEXT,
                    "注册号" TEXT,
                    "组织机构代码" TEXT,
                    "营业期限" TEXT,
                    "国标行业门类" TEXT,
                    "国标行业大类" TEXT,
                    "国标行业中类" TEXT,
                    "国标行业小类" TEXT,
                    "曾用名" TEXT,
                    "英文名" TEXT,
                    "企业规模" TEXT,
                    "经营范围" TEXT,
                    "企业简介" TEXT,
                    "官网" TEXT,
                    "最新年报年份" TEXT,
                    "参保人数" TEXT,
                    "参保人数所属年报" TEXT,

                    -- 行业标签诊断落地字段
                    "suggested_industry_name" TEXT,
                    "suggested_industry_code" TEXT,
                    "match_confidence" REAL,
                    "diagnosis_explanation" TEXT,
                    "diagnosis_status" TEXT,
                    "diagnosis_scenario" TEXT,

                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            self.conn.commit()
            logger.info(f"✓ 表 {table_name} 已就绪")
        except Exception as e:
            self._safe_rollback()
            logger.error(f"✗ 创建 {table_name} 失败: {e}")
            raise

        # 向下兼容逻辑：如果是旧表，动态把新列加上，不破坏旧数据
        new_columns = {
            "suggested_industry_name": "TEXT",
            "suggested_industry_code": "TEXT",
            "match_confidence": "REAL",
            "diagnosis_explanation": "TEXT",
            "diagnosis_status": "TEXT",
            "diagnosis_scenario": "TEXT"
        }
        for col_name, col_type in new_columns.items():
            try:
                self.cursor.execute(f'ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS "{col_name}" {col_type}')
                self.conn.commit()
            except Exception as e:
                self._safe_rollback()  # 如果列已存在会报错回滚，属正常现象，忽略即可

        try:
            self.cursor.execute(f"""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_{table_name}_credit_code
                ON {table_name}("统一社会信用代码")
                WHERE "统一社会信用代码" IS NOT NULL
                  AND "统一社会信用代码" != ''
                  AND "统一社会信用代码" != '-'
            """)
            self.conn.commit()
        except Exception as e:
            self._safe_rollback()
            logger.warning(f"创建信用代码索引跳过（可能已存在）: {e}")

        try:
            self.cursor.execute(f"""
                CREATE INDEX IF NOT EXISTS idx_{table_name}_company_name
                ON {table_name}("系统匹配企业名称")
            """)
            self.conn.commit()
        except Exception as e:
            self._safe_rollback()
            logger.warning(f"创建企业名称索引跳过（可能已存在）: {e}")

    @with_reconnect
    def check_table_has_data(self, table_name):
        try:
            self.cursor.execute(f"SELECT 1 FROM {table_name} LIMIT 1")
            return self.cursor.fetchone() is not None
        except Exception:
            self._safe_rollback()
            return False
