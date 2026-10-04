"""数据导入、企业名称提取与导出打标 Mixin。"""
import pandas as pd
from psycopg2.extras import execute_values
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

    @staticmethod
    def _read_import_dataframe(data_file):
        """读取并规范化导入文件；全量快照在写库前复用此结果做完整性校验。"""
        file_path = str(data_file)
        if file_path.lower().endswith('.csv'):
            try:
                df = pd.read_csv(file_path, encoding='utf-8')
            except UnicodeDecodeError:
                df = pd.read_csv(file_path, encoding='gbk')
        else:
            df = pd.read_excel(file_path, engine='openpyxl')

        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]
        rename_map = {}
        for col in df.columns:
            if col != '统一社会信用代码_营业执照编码' and ('信用代码' in col or '执照' in col):
                rename_map[col] = '统一社会信用代码_营业执照编码'
                break
        if rename_map:
            df = df.rename(columns=rename_map)
        return df

    def prepare_full_snapshot_import(self, data_file):
        """读取、清洗并校验完整名单；此阶段不写数据库。"""
        df = self._read_import_dataframe(data_file)
        required_columns = {'用户名', '客户名'}
        missing_columns = required_columns.difference(df.columns)
        if missing_columns:
            raise ValueError(f"全量快照缺少必填列: {', '.join(sorted(missing_columns))}")

        total_rows = len(df)
        for column in df.columns:
            if pd.api.types.is_string_dtype(df[column]):
                df[column] = df[column].map(
                    lambda value: value.strip() if isinstance(value, str) else value
                )
        invalid_key_rows = df['用户名'].isna() | df['客户名'].isna()
        invalid_key_rows |= df['用户名'].astype(str).str.strip().eq('')
        invalid_key_rows |= df['客户名'].astype(str).str.strip().eq('')
        # 少量居委会等非企业主体可能因上游字段错位而缺少客户名。只在已判定
        # 缺少主键的行内识别并过滤，避免把名称或地址中含“社区”的正常企业误删。
        non_company_filtered = 0
        if invalid_key_rows.any():
            invalid_rows = df.loc[invalid_key_rows]
            non_company_rows = invalid_rows.apply(
                lambda row: any(is_non_company_subject_name(value) for value in row), axis=1
            )
            non_company_filtered = int(non_company_rows.sum())
            if non_company_filtered:
                df = df.drop(index=invalid_rows.index[non_company_rows]).copy()
                logger.info("全量快照过滤 %s 条缺少主键的非企业主体记录", non_company_filtered)
                invalid_key_rows = df['用户名'].isna() | df['客户名'].isna()
                invalid_key_rows |= df['用户名'].astype(str).str.strip().eq('')
                invalid_key_rows |= df['客户名'].astype(str).str.strip().eq('')
        if invalid_key_rows.any():
            sample_rows = ', '.join(str(index + 2) for index in df.index[invalid_key_rows][:5])
            raise ValueError(
                f"全量快照存在 {int(invalid_key_rows.sum())} 条缺少用户名或客户名的记录"
                f"（CSV 数据行示例: {sample_rows}）"
            )

        rows_before_deduplication = len(df)
        df = df.drop_duplicates(subset=['用户名', '客户名'], keep='first').copy()
        return df, {
            'total': total_rows,
            'unique': len(df),
            'duplicates_removed': rows_before_deduplication - len(df),
            'non_company_filtered': non_company_filtered,
        }

    @with_reconnect
    def import_full_snapshot_to_db(self, data_file, table_name, confirm_callback):
        """以单事务应用完整名单；取消、校验或写入失败均不改变旧活跃范围。"""
        self.create_commercial_users_table(table_name)
        df, stats = self.prepare_full_snapshot_import(data_file)
        snapshot_keys = set(zip(df['用户名'].astype(str), df['客户名'].astype(str)))

        try:
            self.cursor.execute(
                f'SELECT "用户名", "客户名" FROM {table_name} WHERE is_active = TRUE'
            )
            active_keys = set(self.cursor.fetchall())
        except Exception:
            self._safe_rollback()
            raise

        preview = {
            **stats,
            'active_after_import': len(snapshot_keys),
            'deactivate_count': len(active_keys - snapshot_keys),
        }
        if not confirm_callback(preview):
            logger.info("已取消全量快照导入，旧活跃范围保持不变")
            return {**preview, 'cancelled': True, 'inserted': 0, 'updated': 0}

        target_columns = [
            '地市', '区县', '供电所', '用户名', '客户名', '行业代码', '行业名称',
            '统一社会信用代码_营业执照编码',
        ]
        valid_columns = [column for column in target_columns if column in df.columns]
        if not valid_columns:
            raise ValueError("全量快照没有可写入的业务字段")

        inserted = updated = 0
        try:
            self.cursor.execute(
                'CREATE TEMP TABLE snapshot_commercial_user_keys ("用户名" TEXT, "客户名" TEXT, '
                'PRIMARY KEY ("用户名", "客户名")) ON COMMIT DROP'
            )
            execute_values(
                self.cursor,
                'INSERT INTO snapshot_commercial_user_keys ("用户名", "客户名") VALUES %s',
                list(snapshot_keys),
                page_size=1000,
            )
            placeholders = ', '.join(['%s'] * len(valid_columns))
            columns_sql = ', '.join(f'"{column}"' for column in valid_columns)
            update_columns = [
                f'"{column}" = EXCLUDED."{column}"'
                for column in valid_columns if column not in ['用户名', '客户名']
            ]
            update_columns.extend([
                'is_active = TRUE',
                'deactivated_at = NULL',
                'updated_at = CURRENT_TIMESTAMP',
            ])
            insert_sql = f"""
                INSERT INTO {table_name} ({columns_sql}) VALUES ({placeholders})
                ON CONFLICT ("用户名", "客户名") DO UPDATE SET
                    {', '.join(update_columns)}
                RETURNING (xmax = 0) AS inserted
            """
            values = [
                tuple(None if pd.isna(row[column]) else str(row[column]) for column in valid_columns)
                for _, row in df.iterrows()
            ]
            result_rows = execute_values(
                self.cursor,
                insert_sql.replace(f"VALUES ({placeholders})", "VALUES %s"),
                values,
                page_size=1000,
                fetch=True,
            )
            inserted = sum(1 for row in result_rows if row[0])
            updated = len(result_rows) - inserted
            self.cursor.execute(f"""
                UPDATE {table_name} AS cu
                SET is_active = FALSE, deactivated_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                WHERE cu.is_active = TRUE
                  AND NOT EXISTS (
                      SELECT 1 FROM snapshot_commercial_user_keys AS snapshot
                      WHERE snapshot."用户名" = cu."用户名"
                        AND snapshot."客户名" = cu."客户名"
                  )
            """)
            deactivated = self.cursor.rowcount
            self.conn.commit()
        except Exception:
            self._safe_rollback()
            raise

        logger.info(
            "全量快照导入完成: 本期活跃 %s 条, 新增 %s 条, 更新 %s 条, 下架 %s 条",
            len(snapshot_keys), inserted, updated, deactivated,
        )
        return {**preview, 'cancelled': False, 'inserted': inserted, 'updated': updated,
                'deactivated': deactivated}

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
                WHERE "用户名" IS NOT NULL AND "已导出" = FALSE AND is_active = TRUE
            """
        else:
            query = f"""
                SELECT DISTINCT "用户名", "统一社会信用代码_营业执照编码"
                FROM {table_commercial}
                WHERE "用户名" IS NOT NULL AND is_active = TRUE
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
                    WHERE "用户名" IS NOT NULL AND is_active = TRUE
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
