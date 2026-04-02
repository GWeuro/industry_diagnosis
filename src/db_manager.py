"""数据库管理模块"""
import psycopg2
from psycopg2 import sql
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
import pandas as pd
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
            conn = psycopg2.connect(host=self.host, port=self.port, user=self.user,
                                    password=self.password, database='postgres')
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
        self.conn = psycopg2.connect(host=self.host, port=self.port, user=self.user,
                                     password=self.password, database=self.database)
        self.cursor = self.conn.cursor()

    def disconnect(self):
        if self.cursor:
            self.cursor.close()
        if self.conn:
            self.conn.close()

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
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE("用户名", "客户名")
                )
            """)
            self.conn.commit()
            logger.info(f"✓ 表 {table_name} 已就绪")
        except Exception as e:
            self.conn.rollback()
            logger.error(f"✗ 创建 {table_name} 失败: {e}")
            raise

        # 兼容旧表补列（独立事务）
        try:
            self.cursor.execute(
                f'ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS "已导出" BOOLEAN DEFAULT FALSE'
            )
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            logger.warning(f"补充 已导出 列跳过（可能已存在）: {e}")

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
                    
                    -- 【新增】行业标签诊断三层匹配落地字段
                    "suggested_industry_name" TEXT,
                    "suggested_industry_code" TEXT,
                    "match_confidence" REAL,
                    "diagnosis_explanation" TEXT,
                    
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            self.conn.commit()
            logger.info(f"✓ 表 {table_name} 已就绪")
        except Exception as e:
            self.conn.rollback()
            logger.error(f"✗ 创建 {table_name} 失败: {e}")
            raise

        # 【向下兼容】如果是旧表，动态把这4个新列加上，不破坏旧数据
        new_columns = {
            "suggested_industry_name": "TEXT",
            "suggested_industry_code": "TEXT",
            "match_confidence": "REAL",
            "diagnosis_explanation": "TEXT"
        }
        for col_name, col_type in new_columns.items():
            try:
                self.cursor.execute(f'ALTER TABLE {table_name} ADD COLUMN "{col_name}" {col_type}')
                self.conn.commit()
            except Exception:
                self.conn.rollback()  # 列已存在会报错回滚，属正常现象，忽略即可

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
            self.conn.rollback()
            logger.warning(f"创建信用代码索引跳过（可能已存在）: {e}")

        try:
            self.cursor.execute(f"""
                CREATE INDEX IF NOT EXISTS idx_{table_name}_company_name
                ON {table_name}("系统匹配企业名称")
            """)
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            logger.warning(f"创建企业名称索引跳过（可能已存在）: {e}")

    def check_table_has_data(self, table_name):
        try:
            self.cursor.execute(f"SELECT 1 FROM {table_name} LIMIT 1")
            return self.cursor.fetchone() is not None
        except Exception:
            self.conn.rollback()
            return False

    def import_excel_to_db(self, excel_file, table_name):
        self.create_commercial_users_table(table_name)

        logger.info(f"开始读取 Excel: {excel_file}")
        df = pd.read_excel(excel_file, engine='openpyxl')
        total_rows = len(df)

        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]
        df_unique = df.drop_duplicates(subset=['用户名', '客户名'], keep='first')
        unique_rows = len(df_unique)
        logger.info(f"读取到 {total_rows} 行，去重后 {unique_rows} 行")

        target_columns = ['地市', '区县', '供电所', '用户名', '客户名', '行业代码', '行业名称', '统一社会信用代码_营业执照编码']
        for col in list(df_unique.columns):
            if '信用代码' in col or '执照' in col:
                df_unique = df_unique.rename(columns={col: '统一社会信用代码_营业执照编码'})

        insert_count = update_count = error_count = 0

        for _, row in df_unique.iterrows():
            try:
                valid_cols = [col for col in target_columns if col in df_unique.columns]
                if not valid_cols:
                    continue

                placeholders = ', '.join(['%s'] * len(valid_cols))
                columns_str = ', '.join([f'"{col}"' for col in valid_cols])
                update_set = ', '.join([
                    f'"{col}" = EXCLUDED."{col}"'
                    for col in valid_cols if col not in ['用户名', '客户名']
                ])

                if update_set:
                    insert_sql = f"""
                        INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})
                        ON CONFLICT ("用户名", "客户名") DO UPDATE SET
                        {update_set}, updated_at = CURRENT_TIMESTAMP
                        RETURNING (xmax = 0) AS inserted
                    """
                else:
                    insert_sql = f"""
                        INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})
                        ON CONFLICT ("用户名", "客户名") DO NOTHING
                        RETURNING TRUE AS inserted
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
        logger.info(f"入库完成: 新增 {insert_count} 条, 更新 {update_count} 条, 失败 {error_count} 条")
        return {'total': total_rows, 'unique': unique_rows, 'inserted': insert_count,
                'updated': update_count, 'error': error_count}

    def extract_enterprise_names(self, table_commercial, table_company="company_info",
                                  incremental=True, auto_mark=False):
        if incremental:
            query = f"""
                SELECT DISTINCT "用户名" FROM {table_commercial}
                WHERE "用户名" IS NOT NULL AND "已导出" = FALSE
            """
        else:
            query = f'SELECT DISTINCT "用户名" FROM {table_commercial} WHERE "用户名" IS NOT NULL'

        try:
            self.cursor.execute(query)
            user_names = [row[0] for row in self.cursor.fetchall()]
        except Exception as e:
            logger.warning(f"提取数据异常，回退全量提取: {e}")
            self.conn.rollback()
            self.cursor.execute(f'SELECT DISTINCT "用户名" FROM {table_commercial} WHERE "用户名" IS NOT NULL')
            user_names = [row[0] for row in self.cursor.fetchall()]

        enterprise_keywords = ['公司', '企业', '集团', '厂', '店', '中心', '工作室', '有限', '股份', '合伙', '个体']
        result = [name for name in user_names if any(k in name for k in enterprise_keywords)]

        if result and auto_mark:
            self.mark_enterprises_as_exported(table_commercial, result)

        return result

    def mark_enterprises_as_exported(self, table_commercial, names):
        if not names:
            return
        try:
            self.cursor.execute(
                f'UPDATE {table_commercial} SET "已导出" = TRUE WHERE "用户名" = ANY(%s)',
                (names,)
            )
            self.conn.commit()
            logger.info(f"✓ 已将 {len(names)} 家企业标记为已导出")
        except Exception as e:
            self.conn.rollback()
            logger.error(f"标记已导出失败: {e}")
            raise

    def upsert_company_info(self, df, table_name):
        self.create_company_info_table(table_name)
        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]
        self.cursor.execute(
            f"SELECT column_name FROM information_schema.columns WHERE table_name = '{table_name}'"
        )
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

                if not original_name and not company_name:
                    stats['skipped'] += 1
                    continue

                data_dict = {}
                for col in df.columns:
                    if col in db_columns and col not in ['id', 'created_at', 'updated_at']:
                        val = row[col]
                        if pd.isna(val) or (isinstance(val, str) and val.strip() in ['', '-']):
                            data_dict[col] = None
                        else:
                            data_dict[col] = str(val).strip()

                if not data_dict:
                    stats['skipped'] += 1
                    continue

                existing_id = None
                if original_name:
                    self.cursor.execute(f'SELECT id FROM {table_name} WHERE "原文件导入名称" = %s', (original_name,))
                    res = self.cursor.fetchone()
                    if res: existing_id = res[0]

                if not existing_id and credit_code:
                    self.cursor.execute(f'SELECT id FROM {table_name} WHERE "统一社会信用代码" = %s', (credit_code,))
                    res = self.cursor.fetchone()
                    if res: existing_id = res[0]

                if not existing_id and company_name and company_name != '未匹配到相关企业':
                    self.cursor.execute(f'SELECT id FROM {table_name} WHERE "系统匹配企业名称" = %s', (company_name,))
                    res = self.cursor.fetchone()
                    if res: existing_id = res[0]

                if existing_id:
                    update_fields, update_values = [], []
                    for col, val in data_dict.items():
                        if val is not None:
                            update_fields.append(f'"{col}" = %s')
                            update_values.append(val)
                    if update_fields:
                        update_sql = f"""
                            UPDATE {table_name}
                            SET {', '.join(update_fields)}, updated_at = CURRENT_TIMESTAMP
                            WHERE id = %s
                        """
                        update_values.append(existing_id)
                        self.cursor.execute(update_sql, update_values)
                        stats['updated'] += 1
                    else:
                        stats['skipped'] += 1
                else:
                    columns = list(data_dict.keys())
                    values = list(data_dict.values())
                    placeholders = ', '.join(['%s'] * len(columns))
                    columns_str = ', '.join([f'"{col}"' for col in columns])
                    self.cursor.execute(
                        f'INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})',
                        values
                    )
                    stats['inserted'] += 1

                self.conn.commit()

            except Exception as e:
                stats['errors'] += 1
                if stats['errors'] <= 5:
                    logger.error(f"处理第 {idx + 1} 行异常 ({company_name}): {e}")
                self.conn.rollback()
                continue

        return stats

    # =========================================================================
    # 以下为智能体 Agent 断点续传、落库、重试核心管理机制
    # =========================================================================

    def reset_all_diagnosis(self, table_name):
        """全量解析前：清空所有企业的诊断记录"""
        try:
            self.cursor.execute(f'''
                UPDATE {table_name}
                SET "suggested_industry_name" = NULL,
                    "suggested_industry_code" = NULL,
                    "match_confidence" = NULL,
                    "diagnosis_explanation" = NULL
            ''')
            self.conn.commit()
            logger.info("♻️ 历史诊断记录已全部清空，准备全量重跑。")
        except Exception as e:
            logger.error(f"清空历史诊断记录失败: {e}")
            self.conn.rollback()

    def get_pending_diagnosis_ids(self, table_name):
        """获取所有待处理企业的 ID 列表（提取到内存，防止死循环重试）"""
        try:
            sql = f"""
                SELECT id FROM {table_name}
                WHERE "suggested_industry_name" IS NULL 
                   OR TRIM("suggested_industry_name") = ''
                   OR "suggested_industry_name" IN ('nan', 'None', 'NaN', 'null', 'NULL', '需人工复核', '解析失败')
                   OR "match_confidence" IS NULL
                   OR "match_confidence" = 0.0
                   OR "match_confidence" = -1.0  -- 抓取上次 API 超时报错的企业以便重试
                ORDER BY id ASC
            """
            self.cursor.execute(sql)
            return [row[0] for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"获取待诊断企业 ID 失败: {e}")
            self.conn.rollback()
            return []

    def get_companies_by_ids(self, table_name, id_list):
        """根据 ID 列表批量获取企业详情（结合 LEFT JOIN 获取原国网行业名称和代码）"""
        if not id_list:
            return []
        try:
            placeholders = ','.join(['%s'] * len(id_list))
            # 【修改】：增加提取 u."行业代码"
            sql = f"""
                SELECT 
                    c.id, 
                    c."系统匹配企业名称", 
                    c."原文件导入名称", 
                    c."国标行业门类", 
                    c."国标行业大类", 
                    c."国标行业中类", 
                    c."国标行业小类", 
                    c."经营范围",
                    u."行业名称" AS "原国网行业名称",
                    u."行业代码" AS "原国网行业代码"
                FROM {table_name} c
                LEFT JOIN commercial_users u 
                    ON c."原文件导入名称" = u."用户名"
                WHERE c.id IN ({placeholders})
            """
            self.cursor.execute(sql, tuple(id_list))
            columns = [desc[0] for desc in self.cursor.description]
            return [dict(zip(columns, row)) for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"按 ID 获取企业数据失败: {e}")
            self.conn.rollback()
            return []

    def update_single_diagnosis(self, table_name, record_id, result_obj=None, is_empty=False):
        """单条诊断结果实时落库"""
        try:
            if is_empty:
                # -2.0 标识：原始数据为空，神仙也算不出来，彻底废弃，后续不再重试
                sql = f'UPDATE {table_name} SET "diagnosis_explanation"=%s, "match_confidence"=-2.0, "suggested_industry_name"=%s WHERE id=%s'
                self.cursor.execute(sql, ("数据彻底缺失，无法诊断", "无法诊断", record_id))
            elif not result_obj or result_obj.match_confidence == -1.0:
                # -1.0 标识：大模型报错或超时，打上标记，下次选“增量”时会被再次捞起来重试
                explanation = result_obj.diagnosis_explanation if result_obj else "大模型调用超时或报错"
                sql = f'UPDATE {table_name} SET "diagnosis_explanation"=%s, "match_confidence"=-1.0, "suggested_industry_name"=%s WHERE id=%s'
                self.cursor.execute(sql, (explanation, "解析失败", record_id))
            else:
                s_name = result_obj.suggested_industry_name if result_obj.suggested_industry_name else "需人工复核"
                conf = result_obj.match_confidence
                # 避开判定为脏数据的 0.0
                if conf == 0.0: conf = 0.01

                sql = f'''
                    UPDATE {table_name}
                    SET "suggested_industry_name" = %s,
                        "suggested_industry_code" = %s,
                        "match_confidence" = %s,
                        "diagnosis_explanation" = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                '''
                self.cursor.execute(sql, (s_name, result_obj.suggested_industry_code, conf, result_obj.diagnosis_explanation, record_id))
            self.conn.commit()
        except Exception as e:
            logger.error(f"单条诊断结果落库失败 (ID: {record_id}): {e}")
            self.conn.rollback()