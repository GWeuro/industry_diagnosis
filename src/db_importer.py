"""数据导入、企业名称提取与导出打标 Mixin。"""
import pandas as pd
from src.db_connection import with_reconnect
from src.enterprise_identity import has_valid_enterprise_certificate, is_non_company_subject_name
from utils.logger import setup_logger

logger = setup_logger("db_manager")


class ImporterMixin:
    """数据导入、企业名称提取与导出打标。"""

    @with_reconnect
    def import_data_to_db(self, data_file, table_name):
        self.create_commercial_users_table(table_name)

        logger.info(f"开始读取文件: {data_file}")

        file_path = str(data_file)
        if file_path.lower().endswith('.csv'):
            try:
                df = pd.read_csv(file_path, encoding='utf-8')
            except UnicodeDecodeError:
                df = pd.read_csv(file_path, encoding='gbk')
        else:
            df = pd.read_excel(file_path, engine='openpyxl')

        total_rows = len(df)

        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]
        df_unique = df.drop_duplicates(subset=['用户名', '客户名'], keep='first')
        unique_rows = len(df_unique)
        logger.info(f"读取到 {total_rows} 行，去重后 {unique_rows} 行")

        # target_columns 不含 已导出，重新导入不会重置打标记录
        target_columns = ['地市', '区县', '供电所', '用户名', '客户名', '行业代码', '行业名称', '统一社会信用代码_营业执照编码']

        # BUG FIX: 只取第一个匹配列重命名，避免多列同名
        rename_map = {}
        for col in df_unique.columns:
            if col != '统一社会信用代码_营业执照编码' and ('信用代码' in col or '执照' in col):
                rename_map[col] = '统一社会信用代码_营业执照编码'
                break  # 只取第一个匹配列
        if rename_map:
            df_unique = df_unique.rename(columns=rename_map)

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

                # BUG FIX: 每行成功后立即 commit，防止后续行 rollback 回滚已成功的行
                self.conn.commit()

            except Exception as e:
                error_count += 1
                if error_count <= 3:
                    logger.error(f"插入数据出错 (仅展示前3条): {e}")
                self._safe_rollback()
                continue

        logger.info(f"入库完成: 新增 {insert_count} 条, 更新 {update_count} 条, 失败 {error_count} 条")
        return {'total': total_rows, 'unique': unique_rows, 'inserted': insert_count,
                'updated': update_count, 'error': error_count}

    @with_reconnect
    def extract_enterprise_names(self, table_commercial, table_company="company_info",
                                  incremental=True, auto_mark=False):
        """
        提取纯企业名称。
        incremental=True：只提取 已导出=FALSE 的记录。
        auto_mark=False（默认）：不自动打标，由调用方在确认处理完成后手动调用
                                 mark_enterprises_as_exported()，避免误打标。
        """
        if incremental:
            query = f"""
                SELECT DISTINCT "用户名", "统一社会信用代码_营业执照编码"
                FROM {table_commercial}
                WHERE "用户名" IS NOT NULL AND "已导出" = FALSE
            """
        else:
            query = f"""
                SELECT DISTINCT "用户名", "统一社会信用代码_营业执照编码"
                FROM {table_commercial}
                WHERE "用户名" IS NOT NULL
            """

        try:
            self.cursor.execute(query)
            user_rows = self.cursor.fetchall()
        except Exception as e:
            logger.warning(f"提取数据异常，尝试回退全量提取: {e}")
            self._safe_rollback()
            try:
                self.cursor.execute(f"""
                    SELECT DISTINCT "用户名", "统一社会信用代码_营业执照编码"
                    FROM {table_commercial}
                    WHERE "用户名" IS NOT NULL
                """)
                user_rows = self.cursor.fetchall()
            except Exception as e2:
                logger.error(f"回退全量提取依然失败: {e2}")
                self._safe_rollback()
                return []

        result = [
            name
            for name, credit_code in user_rows
            if has_valid_enterprise_certificate(credit_code)
            and not is_non_company_subject_name(name)
        ]

        # 只有显式传入 auto_mark=True 时才自动打标（向后兼容旧调用方）
        if result and auto_mark:
            self.mark_enterprises_as_exported(table_commercial, result)

        return result

    @with_reconnect
    def mark_enterprises_as_exported(self, table_commercial, names):
        """将指定企业名称列表标记为已导出，调用时机由外部控制"""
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
            self._safe_rollback()
            logger.error(f"标记已导出失败: {e}")
            raise
