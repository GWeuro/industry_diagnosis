"""诊断结果 CRUD、upsert、通用查询 Mixin。"""
import pandas as pd
from src.db_connection import with_reconnect, normalize_diagnosis_scenario
from utils.logger import setup_logger

logger = setup_logger("db_manager")

# 批量提交大小
UPSERT_BATCH_SIZE = 200


class DiagnosisMixin:
    """诊断结果读写、企业信息 upsert、通用查询。"""

    @with_reconnect
    def get_diagnosis_progress_counts(self, table_name):
        """按实际诊断队列口径统计总量与待处理量。"""
        try:
            sql = f"""
                WITH diagnosis_user_scope AS (
                    SELECT
                        "用户名",
                        MIN(NULLIF(TRIM("统一社会信用代码_营业执照编码"), '')) AS "原始证照号"
                    FROM commercial_users
                    WHERE is_active = TRUE
                    GROUP BY "用户名"
                ),
                scoped_company AS (
                    SELECT
                        ci.id,
                        ci."suggested_industry_name",
                        ci."match_confidence",
                        ci."diagnosis_scenario",
                        ci."diagnosis_explanation"
                    FROM {table_name} ci
                    LEFT JOIN diagnosis_user_scope cu
                        ON cu."用户名" = ci."原文件导入名称"
                    WHERE (
                        UPPER(REGEXP_REPLACE(TRIM(COALESCE(cu."原始证照号", '')), '[^0-9A-Z]', '', 'g'))
                            ~ '^9[0-9A-HJ-NPQRTUWXY]{{17}}$'
                        OR UPPER(REGEXP_REPLACE(TRIM(COALESCE(cu."原始证照号", '')), '[^0-9A-Z]', '', 'g'))
                            ~ '^[0-9]{{15}}$'
                    )
                    AND COALESCE(ci."原文件导入名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
                    AND COALESCE(ci."系统匹配企业名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
                    AND COALESCE(ci."企业(机构)类型", '') !~ '(村级集体|村民委员会|居民委员会|基层工会|宗教活动场所|事业单位|机关|社会组织|编办|民办非企业)'
                )
                SELECT
                    (SELECT COUNT(*) FROM {table_name}) AS total_count,
                    COUNT(*) AS scoped_total_count,
                    COUNT(*) FILTER (
                        WHERE "suggested_industry_name" IS NULL
                           OR TRIM("suggested_industry_name") = ''
                           OR "suggested_industry_name" IN ('nan', 'None', 'NaN', 'null', 'NULL')
                           OR "match_confidence" IS NULL
                           OR "match_confidence" = 0.0
                           OR "match_confidence" = -0.5
                           OR "diagnosis_scenario" = '临时Mock'
                           OR "diagnosis_explanation" LIKE '[临时Mock-LLM超时]%%'
                    ) AS pending_count
                FROM scoped_company
            """
            self.cursor.execute(sql)
            row = self.cursor.fetchone()
            if not row:
                return {"total_count": 0, "scoped_total_count": 0, "pending_count": 0}
            return {
                "total_count": row[0],
                "scoped_total_count": row[1],
                "pending_count": row[2],
            }
        except Exception as e:
            logger.error(f"获取诊断进度统计失败: {e}")
            self._safe_rollback()
            return {"total_count": 0, "scoped_total_count": 0, "pending_count": 0}

    @with_reconnect
    def get_pending_diagnosis_companies(self, table_name, limit=500, include_completed=False, after_id=None):
        """获取诊断队列企业；全量重算时可包含已完成记录并按 id 翻页。"""
        try:
            recompute_filter = ""
            params = []
            if after_id is not None:
                recompute_filter += " AND ci.id > %s"
                params.append(after_id)
            if not include_completed:
                recompute_filter += """
                  AND (
                       ci."suggested_industry_name" IS NULL
                    OR TRIM(ci."suggested_industry_name") = ''
                    OR ci."suggested_industry_name" IN ('nan', 'None', 'NaN', 'null', 'NULL')
                    OR ci."match_confidence" IS NULL
                    OR ci."match_confidence" = 0.0
                    OR ci."match_confidence" = -0.5
                    OR ci."diagnosis_scenario" = '临时Mock'
                    OR ci."diagnosis_explanation" LIKE '[临时Mock-LLM超时]%%'
                  )
                """
            params.append(limit)

            # 把 commercial_users 的当前行业名称/代码按企业名聚合后带出，供第二层多层级模糊匹配使用
            sql = f"""
                SELECT
                    ci.id,
                    ci."系统匹配企业名称",
                    ci."原文件导入名称",
                    ci."国标行业门类",
                    ci."国标行业大类",
                    ci."国标行业中类",
                    ci."国标行业小类",
                    ci."统一社会信用代码",
                    ci."经营范围",
                    cu."国网行业名称候选",
                    cu."国网行业代码候选",
                    cu."原始证照号"
                FROM {table_name} ci
                LEFT JOIN (
                    SELECT
                        "用户名",
                        MIN(NULLIF(TRIM("统一社会信用代码_营业执照编码"), '')) AS "原始证照号",
                        STRING_AGG(DISTINCT TRIM("行业名称"), '||')
                            FILTER (WHERE "行业名称" IS NOT NULL AND TRIM("行业名称") <> '') AS "国网行业名称候选",
                        STRING_AGG(DISTINCT TRIM("行业代码"), '||')
                            FILTER (WHERE "行业代码" IS NOT NULL AND TRIM("行业代码") <> '') AS "国网行业代码候选"
                    FROM commercial_users
                    WHERE is_active = TRUE
                    GROUP BY "用户名"
                ) cu
                    ON cu."用户名" = ci."原文件导入名称"
                WHERE (
                    UPPER(REGEXP_REPLACE(TRIM(COALESCE(cu."原始证照号", '')), '[^0-9A-Z]', '', 'g'))
                        ~ '^9[0-9A-HJ-NPQRTUWXY]{{17}}$'
                    OR UPPER(REGEXP_REPLACE(TRIM(COALESCE(cu."原始证照号", '')), '[^0-9A-Z]', '', 'g'))
                        ~ '^[0-9]{{15}}$'
                  )
                  {recompute_filter}
                  AND COALESCE(ci."原文件导入名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
                  AND COALESCE(ci."系统匹配企业名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
                  AND COALESCE(ci."企业(机构)类型", '') !~ '(村级集体|村民委员会|居民委员会|基层工会|宗教活动场所|事业单位|机关|社会组织|编办|民办非企业)'
                ORDER BY ci.id ASC
                LIMIT %s
            """
            self.cursor.execute(sql, params)
            columns = [desc[0] for desc in self.cursor.description]
            return [dict(zip(columns, row)) for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"获取待诊断企业失败: {e}")
            self._safe_rollback()
            return []

    @with_reconnect
    def reset_all_diagnosis_results(self, table_name):
        """清空全部诊断结果字段，使所有企业重新进入诊断队列。"""
        try:
            self.create_company_info_table(table_name)
            self.cursor.execute(f"""
                UPDATE {table_name}
                SET
                    "suggested_industry_name" = NULL,
                    "suggested_industry_code" = NULL,
                    "match_confidence" = NULL,
                    "diagnosis_explanation" = NULL,
                    "diagnosis_status" = NULL,
                    "diagnosis_scenario" = NULL,
                    updated_at = CURRENT_TIMESTAMP
            """)
            affected_rows = self.cursor.rowcount
            self.conn.commit()
            logger.info("✓ 已清空 %s 条企业诊断结果，等待按最新规则重跑", affected_rows)
            return affected_rows
        except Exception as e:
            logger.error(f"清空诊断结果失败: {e}")
            self._safe_rollback()
            raise

    @with_reconnect
    def update_single_diagnosis(self, table_name, record_id, result_obj=None, is_empty=False):
        """单条诊断结果实时落库"""
        try:
            if is_empty or not result_obj:
                # 【防死循环机制】：彻底无法诊断的数据，置信度设为 -1.0 标记为废弃，避免下次再被抓取
                sql = f'''
                    UPDATE {table_name}
                    SET "diagnosis_explanation"=%s,
                        "match_confidence"=-1.0,
                        "suggested_industry_name"=%s,
                        "suggested_industry_code"=%s,
                        "diagnosis_status"=%s,
                        "diagnosis_scenario"=%s
                    WHERE id=%s
                '''
                self.cursor.execute(sql, ("数据缺失或大模型宕机，无法诊断", None, None, "需人工复核", "场景9", record_id))
            else:
                s_name = getattr(result_obj, "suggested_industry_name", "") or None
                s_code = getattr(result_obj, "suggested_industry_code", "") or None
                conf = result_obj.match_confidence
                # 如果LLM碰巧返回0.0，微调为0.01，避开待处理数据的 0.0 阈值
                status = getattr(result_obj, "diagnosis_status", "") or ""
                scenario = normalize_diagnosis_scenario(getattr(result_obj, "diagnosis_scenario", ""))
                if status == "疑似错误" and not s_name and not s_code:
                    status = "需人工复核"
                if conf == 0.0:
                    conf = 0.01

                sql = f'''
                    UPDATE {table_name}
                    SET "suggested_industry_name" = %s,
                        "suggested_industry_code" = %s,
                        "match_confidence" = %s,
                        "diagnosis_explanation" = %s,
                        "diagnosis_status" = %s,
                        "diagnosis_scenario" = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                '''
                self.cursor.execute(sql, (
                    s_name,
                    s_code,
                    conf,
                    result_obj.diagnosis_explanation,
                    status,
                    scenario,
                    record_id
                ))
            self.conn.commit()
        except Exception as e:
            logger.error(f"单条诊断结果落库失败 (ID: {record_id}): {e}")
            self._safe_rollback()
            raise

    @with_reconnect
    def upsert_company_info(self, df, table_name):
        self.create_company_info_table(table_name)

        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]

        try:
            self.cursor.execute(
                f"SELECT column_name FROM information_schema.columns WHERE table_name = '{table_name}'"
            )
            db_columns = [row[0] for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"获取表列信息失败: {e}")
            self._safe_rollback()
            raise

        stats = {'inserted': 0, 'updated': 0, 'skipped': 0, 'errors': 0}

        for idx, row in df.iterrows():
            try:
                credit_code = row.get('统一社会信用代码', '')
                company_name = row.get('系统匹配企业名称', '')
                original_name = row.get('原文件导入名称', '')

                if pd.isna(credit_code) or str(credit_code).strip() in ['', '-']:
                    credit_code = None
                else:
                    credit_code = str(credit_code).strip()

                if pd.isna(company_name) or str(company_name).strip() in ['', '-']:
                    company_name = None
                else:
                    company_name = str(company_name).strip()

                if pd.isna(original_name) or str(original_name).strip() in ['', '-']:
                    original_name = None
                else:
                    original_name = str(original_name).strip()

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
                    self.cursor.execute(
                        f'SELECT id FROM {table_name} WHERE "原文件导入名称" = %s', (original_name,)
                    )
                    res = self.cursor.fetchone()
                    if res:
                        existing_id = res[0]

                if not existing_id and credit_code:
                    self.cursor.execute(
                        f'SELECT id FROM {table_name} WHERE "统一社会信用代码" = %s', (credit_code,)
                    )
                    res = self.cursor.fetchone()
                    if res:
                        existing_id = res[0]

                if not existing_id and company_name and company_name != '未匹配到相关企业':
                    self.cursor.execute(
                        f'SELECT id FROM {table_name} WHERE "系统匹配企业名称" = %s', (company_name,)
                    )
                    res = self.cursor.fetchone()
                    if res:
                        existing_id = res[0]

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

                # 性能优化：批量提交，每 UPSERT_BATCH_SIZE 行 commit 一次
                if (idx + 1) % UPSERT_BATCH_SIZE == 0:
                    self.conn.commit()

            except Exception as e:
                stats['errors'] += 1
                if stats['errors'] <= 5:
                    logger.error(f"处理第 {idx + 1} 行异常 ({company_name}): {e}")
                self._safe_rollback()
                continue

        # 提交剩余未 commit 的行
        try:
            self.conn.commit()
        except Exception as e:
            logger.error(f"入库最终提交失败: {e}")
            self._safe_rollback()

        return stats

    @with_reconnect
    def execute_query(self, query, params=None, fetch="all"):
        """
        通用查询执行方法，支持自动重连。
        fetch: "all" 返回所有行（字典列表）, "one" 返回第一行（字典）, None 仅执行不返回。
        """
        try:
            self.cursor.execute(query, params)
            if fetch == "all":
                if self.cursor.description:
                    columns = [desc[0] for desc in self.cursor.description]
                    return [dict(zip(columns, row)) for row in self.cursor.fetchall()]
                return []
            elif fetch == "one":
                if self.cursor.description:
                    row = self.cursor.fetchone()
                    if row:
                        columns = [desc[0] for desc in self.cursor.description]
                        return dict(zip(columns, row))
                return None
            else:
                self.conn.commit()
                return self.cursor.rowcount
        except Exception as e:
            logger.error(f"执行通用查询失败: {e}")
            self._safe_rollback()
            raise
