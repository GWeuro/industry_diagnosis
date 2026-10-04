import importlib.util
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "db_importer.py"
SPEC = importlib.util.spec_from_file_location("db_importer", MODULE_PATH)
db_importer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(db_importer)


class FullSnapshotPreparationTest(unittest.TestCase):
    def _write_csv(self, content):
        temporary = tempfile.NamedTemporaryFile(mode="w", suffix=".csv", encoding="utf-8", delete=False)
        self.addCleanup(lambda: Path(temporary.name).unlink(missing_ok=True))
        temporary.write(content)
        temporary.close()
        return temporary.name

    def test_full_snapshot_trims_and_deduplicates_by_username_and_customer(self):
        path = self._write_csv(
            "用户名,客户名,行业名称\n 企业A , 客户A ,制造业\n企业A,客户A,重复记录\n企业B,客户B,批发业\n"
        )

        dataframe, stats = db_importer.ImporterMixin().prepare_full_snapshot_import(path)

        self.assertEqual(
            stats,
            {"total": 3, "unique": 2, "duplicates_removed": 1, "non_company_filtered": 0},
        )
        self.assertEqual(
            list(zip(dataframe["用户名"], dataframe["客户名"])),
            [("企业A", "客户A"), ("企业B", "客户B")],
        )

    def test_full_snapshot_rejects_missing_identity_keys_before_database_write(self):
        path = self._write_csv("用户名,客户名\n企业A,\n")

        with self.assertRaisesRegex(ValueError, "缺少用户名或客户名"):
            db_importer.ImporterMixin().prepare_full_snapshot_import(path)

    def test_full_snapshot_ignores_non_company_row_with_missing_identity_key(self):
        path = self._write_csv(
            "地市,用户名,客户名\n"
            "福州市晋安区鼓山镇福茶社区居民委员会,553501117573791983,\n"
            ",企业A,客户A\n"
        )

        dataframe, stats = db_importer.ImporterMixin().prepare_full_snapshot_import(path)

        self.assertEqual(list(zip(dataframe["用户名"], dataframe["客户名"])), [("企业A", "客户A")])
        self.assertEqual(stats["non_company_filtered"], 1)

    def test_cancelled_full_snapshot_only_reads_current_scope(self):
        path = self._write_csv("用户名,客户名\n企业A,客户A\n")

        class Cursor:
            def __init__(self):
                self.queries = []

            def execute(self, query, params=None):
                self.queries.append(query)

            def fetchall(self):
                return [("旧企业", "旧客户")]

        class Connection:
            def commit(self):
                raise AssertionError("取消的全量快照不应提交事务")

        class Importer(db_importer.ImporterMixin):
            def __init__(self):
                self.cursor = Cursor()
                self.conn = Connection()

            def create_commercial_users_table(self, table_name):
                pass

        importer = Importer()
        result = db_importer.ImporterMixin.import_full_snapshot_to_db.__wrapped__(
            importer, path, "commercial_users", lambda preview: False
        )

        self.assertTrue(result["cancelled"])
        self.assertEqual(result["deactivate_count"], 1)
        self.assertEqual(len(importer.cursor.queries), 1)

    def test_full_snapshot_write_error_rolls_back_without_commit(self):
        path = self._write_csv("用户名,客户名\n企业A,客户A\n")

        class Cursor:
            def execute(self, query, params=None):
                pass

            def fetchall(self):
                return [("旧企业", "旧客户")]

        class Connection:
            closed = 0

            def __init__(self):
                self.commit_count = 0
                self.rollback_count = 0

            def commit(self):
                self.commit_count += 1

            def rollback(self):
                self.rollback_count += 1

        class Importer(db_importer.ImporterMixin):
            def __init__(self):
                self.cursor = Cursor()
                self.conn = Connection()

            def create_commercial_users_table(self, table_name):
                pass

            def _safe_rollback(self):
                self.conn.rollback()

        importer = Importer()
        with patch.object(db_importer, "execute_values", side_effect=RuntimeError("写入失败")):
            with self.assertRaisesRegex(RuntimeError, "写入失败"):
                db_importer.ImporterMixin.import_full_snapshot_to_db.__wrapped__(
                    importer, path, "commercial_users", lambda preview: True
                )

        self.assertEqual(importer.conn.commit_count, 0)
        self.assertEqual(importer.conn.rollback_count, 1)

    def test_incremental_import_never_deactivates_existing_records(self):
        path = self._write_csv("用户名,客户名\n企业A,客户A\n")

        class Cursor:
            def __init__(self):
                self.queries = []

            def execute(self, query, params=None):
                self.queries.append(query)

            def fetchone(self):
                return (True,)

        class Connection:
            closed = 0

            def commit(self):
                pass

            def rollback(self):
                pass

        class Importer(db_importer.ImporterMixin):
            def __init__(self):
                self.cursor = Cursor()
                self.conn = Connection()

            def create_commercial_users_table(self, table_name):
                pass

        importer = Importer()
        result = db_importer.ImporterMixin.import_data_to_db.__wrapped__(
            importer, path, "commercial_users"
        )

        self.assertEqual(result["error"], 0)
        executed_sql = "\n".join(importer.cursor.queries)
        self.assertNotIn("is_active = FALSE", executed_sql)
        self.assertNotIn("deactivated_at", executed_sql)


if __name__ == "__main__":
    unittest.main()
