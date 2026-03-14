"""数据库管理模块"""
import psycopg2
from psycopg2 import sql
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
import pandas as pd
from typing import Dict, List
from utils.logger import setup_logger

logger = setup_logger("db_manager")

class DatabaseManager:
    def __init__(self, host, port, user, password, database):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database
        self.conn = None
        self.cursor = None

    def create_database_if_not_exists(self):
        try:
            conn = psycopg2.connect(host=self.host, port=self.port, user=self.user, password=self.password, database='postgres')
            conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (self.database,))
            if not cursor.fetchone():
                cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database)))
                logger.info(f"✓ 数据库 '{self.database}' 创建成功")
            cursor.close()
            conn.close()
        except Exception as e:
            logger.error(f"✗ 创建数据库失败: {e}")
            raise

    def connect(self):
        self.conn = psycopg2.connect(host=self.host, port=self.port, user=self.user, password=self.password, database=self.database)
        self.cursor = self.conn.cursor()

    def disconnect(self):
        if self.cursor: self.cursor.close()
        if self.conn: self.conn.close()

    def create_commercial_users_table(self, table_name):
        create_table_sql = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id SERIAL PRIMARY KEY, 地市 TEXT, 区县 TEXT, 供电所 TEXT, 用户名 TEXT, 客户名 TEXT, 
            行业代码 TEXT, 行业名称 TEXT, 统一社会信用代码_营业执照编码 TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(用户名, 客户名)
        );
        """
        self.cursor.execute(create_table_sql)
        self.conn.commit()

    def create_company_info_table(self, table_name):
        create_table_sql = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id SERIAL PRIMARY KEY,
            原文件导入名称 TEXT,
            系统匹配企业名称 TEXT,
            登记状态 TEXT,
            统一社会信用代码 TEXT,
            法定代表人 TEXT,
            成立日期 TEXT,
            核准日期 TEXT,
            注册资本 TEXT,
            实缴资本 TEXT,
            电话 TEXT,
            更多电话 TEXT,
            所属省份 TEXT,
            所属城市 TEXT,
            所属区县 TEXT,
            企业地址 TEXT,
            通信地址 TEXT,
            邮箱 TEXT,
            更多邮箱 TEXT,
            登记机关 TEXT,
            "企业(机构)类型" TEXT,
            纳税人资质 TEXT,
            纳税人识别号 TEXT,
            注册号 TEXT,
            组织机构代码 TEXT,
            营业期限 TEXT,
            国标行业门类 TEXT,
            国标行业大类 TEXT,
            国标行业中类 TEXT,
            国标行业小类 TEXT,
            曾用名 TEXT,
            英文名 TEXT,
            企业规模 TEXT,
            经营范围 TEXT,
            企业简介 TEXT,
            官网 TEXT,
            最新年报年份 TEXT,
            参保人数 TEXT,
            参保人数所属年报 TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_{table_name}_credit_code ON {table_name}(统一社会信用代码) 
            WHERE 统一社会信用代码 IS NOT NULL AND 统一社会信用代码 != '' AND 统一社会信用代码 != '-';
        CREATE INDEX IF NOT EXISTS idx_{table_name}_company_name ON {table_name}(系统匹配企业名称);
        """
        self.cursor.execute(create_table_sql)
        self.conn.commit()

    
    def check_table_has_data(self, table_name):
        """检查指定表中是否存在数据"""
        try:
            self.cursor.execute(f"SELECT 1 FROM {table_name} LIMIT 1")
            has_data = self.cursor.fetchone() is not None
            return has_data
        except Exception as e:
            self.conn.rollback()
            return False

    def import_excel_to_db(self, excel_file, table_name):
        logger.info(f"开始读取 Excel: {excel_file}")
        df = pd.read_excel(excel_file, engine='openpyxl')
        total_rows = len(df)

        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]
        df_unique = df.drop_duplicates(subset=['用户名', '客户名'], keep='first')
        unique_rows = len(df_unique)

        logger.info(f"读取到 {total_rows} 行，按'用户名+客户名'去重后剩余 {unique_rows} 行。")

        target_columns = ['地市', '区县', '供电所', '用户名', '客户名', '行业代码', '行业名称', '统一社会信用代码_营业执照编码']

        for col in df_unique.columns:
            if '信用代码' in col or '执照' in col:
                df_unique = df_unique.rename(columns={col: '统一社会信用代码_营业执照编码'})

        insert_count = 0
        update_count = 0
        error_count = 0

        for _, row in df_unique.iterrows():
            try:
                valid_cols = [col for col in target_columns if col in df_unique.columns]
                if not valid_cols:
                    continue

                placeholders = ', '.join(['%s'] * len(valid_cols))
                columns_str = ', '.join([f'"{col}"' for col in valid_cols])

                update_set = ', '.join([f'"{col}" = EXCLUDED."{col}"' for col in valid_cols if col not in ['用户名', '客户名']])

                if update_set:
                    insert_sql = f"""
                    INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})
                    ON CONFLICT (用户名, 客户名) DO UPDATE SET
                    {update_set}, updated_at = CURRENT_TIMESTAMP
                    RETURNING (xmax = 0) AS inserted;
                    """
                else:
                    insert_sql = f"""
                    INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})
                    ON CONFLICT (用户名, 客户名) DO NOTHING
                    RETURNING True AS inserted;
                    """

                values = [None if pd.isna(row[col]) else str(row[col]) for col in valid_cols]
                self.cursor.execute(insert_sql, values)

                result = self.cursor.fetchone()
                if result and result[0]:
                    insert_count += 1
                else:
                    update_count += 1

            except Exception as e:
                error_count += 1
                if error_count <= 3:
                    logger.error(f"插入数据出错 (仅展示前3条): {e}")
                self.conn.rollback()
                continue

        self.conn.commit()
        logger.info(f"入库完成: 新增 {insert_count} 条, 更新 {update_count} 条, 失败 {error_count} 条。")
        return {'total': total_rows, 'unique': unique_rows, 'inserted': insert_count, 'updated': update_count, 'error': error_count}

    def extract_enterprise_names(self, table_commercial, table_company="company_info", incremental=True):
        """
        提取纯企业名称。
        参数 incremental: 若为 True，则对比 company_info 表，做增量提取；若为 False，则全量提取。
        """
        if incremental:
            query = f"""
            SELECT DISTINCT "用户名" FROM {table_commercial} 
            WHERE "用户名" IS NOT NULL
            EXCEPT
            SELECT DISTINCT "原文件导入名称" FROM {table_company}
            WHERE "原文件导入名称" IS NOT NULL
            """
        else:
            query = f'SELECT DISTINCT "用户名" FROM {table_commercial} WHERE "用户名" IS NOT NULL'

        try:
            self.cursor.execute(query)
            user_names = [row[0] for row in self.cursor.fetchall()]
        except Exception as e:
            logger.warning(f"提取数据时遇到异常(表可能不存在)，将回退至全量提取: {e}")
            self.conn.rollback()
            self.cursor.execute(f'SELECT DISTINCT "用户名" FROM {table_commercial} WHERE "用户名" IS NOT NULL')
            user_names = [row[0] for row in self.cursor.fetchall()]

        enterprise_keywords = ['公司', '企业', '集团', '厂', '店', '中心', '工作室', '有限', '股份', '合伙', '个体']
        return [name for name in user_names if any(k in name for k in enterprise_keywords)]

    def upsert_company_info(self, df, table_name):
        # 清理列名中的多余字符，确保严格匹配
        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]

        # 动态获取数据库表中实际存在的列
        self.cursor.execute(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{table_name}'")
        db_columns = [row[0] for row in self.cursor.fetchall()]

        stats = {'inserted': 0, 'updated': 0, 'skipped': 0, 'errors': 0}

        for idx, row in df.iterrows():
            try:
                credit_code = row.get('统一社会信用代码', '')
                company_name = row.get('系统匹配企业名称', '')
                original_name = row.get('原文件导入名称', '')

                if pd.isna(credit_code) or str(credit_code).strip() in ['', '-']: credit_code = None
                else: credit_code = str(credit_code).strip()

                if pd.isna(company_name) or str(company_name).strip() in ['', '-']: company_name = None
                else: company_name = str(company_name).strip()

                if pd.isna(original_name) or str(original_name).strip() in ['', '-']: original_name = None
                else: original_name = str(original_name).strip()

                # 哪怕是未匹配，原文件导入名称也是必须有的，如果连这个都没有，视为无效废行
                if not original_name and not company_name:
                    stats['skipped'] += 1
                    continue

                # 构建我们要插入/更新的数据字典
                data_dict = {}
                for col in df.columns:
                    # 匹配数据库列名时，忽略引号差异
                    if col in db_columns and col not in ['id', 'created_at', 'updated_at']:
                        val = row[col]
                        if pd.isna(val) or (isinstance(val, str) and val.strip() in ['', '-']):
                            data_dict[col] = None
                        else:
                            data_dict[col] = str(val).strip()

                if not data_dict:
                    stats['skipped'] += 1
                    continue

                # 查询记录是否存在 (优先级: 原文件导入名称 -> 统一社会信用代码 -> 系统匹配企业名称)
                existing_id = None

                # 1. 优先拿“原文件导入名称”匹配（解决以前查不到，现在查到了的覆盖更新问题）
                if original_name:
                    self.cursor.execute(f'SELECT id FROM {table_name} WHERE "原文件导入名称" = %s', (original_name,))
                    res = self.cursor.fetchone()
                    if res: existing_id = res[0]

                # 2. 如果没匹配上，拿信用代码去匹配
                if not existing_id and credit_code:
                    self.cursor.execute(f'SELECT id FROM {table_name} WHERE "统一社会信用代码" = %s', (credit_code,))
                    res = self.cursor.fetchone()
                    if res: existing_id = res[0]

                # 3. 最后拿系统匹配企业名称匹配 (排除掉'未匹配到相关企业'这种无意义通用词)
                if not existing_id and company_name and company_name != '未匹配到相关企业':
                    self.cursor.execute(f'SELECT id FROM {table_name} WHERE "系统匹配企业名称" = %s', (company_name,))
                    res = self.cursor.fetchone()
                    if res: existing_id = res[0]

                if existing_id:
                    # 更新逻辑
                    update_fields, update_values = [], []
                    for col, val in data_dict.items():
                        if val is not None:
                            update_fields.append(f'"{col}" = %s')
                            update_values.append(val)

                    if update_fields:
                        update_sql = f'UPDATE {table_name} SET {", ".join(update_fields)}, updated_at = CURRENT_TIMESTAMP WHERE id = %s'
                        update_values.append(existing_id)
                        self.cursor.execute(update_sql, update_values)
                        stats['updated'] += 1
                    else:
                        stats['skipped'] += 1
                else:
                    # 插入逻辑
                    columns = list(data_dict.keys())
                    values = list(data_dict.values())
                    placeholders = ', '.join(['%s'] * len(columns))
                    # 必须要加双引号，特别是应对 "企业(机构)类型" 这种列
                    columns_str = ', '.join([f'"{col}"' for col in columns])
                    insert_sql = f'INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})'

                    self.cursor.execute(insert_sql, values)
                    stats['inserted'] += 1

            except Exception as e:
                stats['errors'] += 1
                if stats['errors'] <= 5:
                    logger.error(f"处理第 {idx+1} 行异常 ({company_name}): {e}")
                self.conn.rollback()
                continue

        self.conn.commit()
        return stats
