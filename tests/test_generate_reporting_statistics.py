import importlib.util
import re
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "generate_reporting_statistics.py"
SPEC = importlib.util.spec_from_file_location("generate_reporting_statistics", MODULE_PATH)
generate_reporting_statistics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generate_reporting_statistics)

normalize_scene = generate_reporting_statistics.normalize_scene


class GenerateReportingStatisticsTest(unittest.TestCase):
    def test_normalize_scene_removes_spaces_and_folds_bare_scene(self):
        self.assertEqual(normalize_scene("场景 9"), "场景9")
        self.assertEqual(normalize_scene(" 场景2 "), "场景2")
        self.assertEqual(normalize_scene("场景"), "场景2")
        self.assertEqual(normalize_scene(""), "未标注场景")

    def test_reporting_queries_limit_commercial_users_to_active_snapshot(self):
        eligible_cte = generate_reporting_statistics.ELIGIBLE_COMPANY_CTE
        self.assertRegex(
            eligible_cte,
            re.compile(
                r"WHERE is_active = TRUE\s+AND \(\s+"
                r"UPPER\(REGEXP_REPLACE.*?\^9\[0-9A-HJ-NPQRTUWXY\].*?\s+OR\s+"
                r"UPPER\(REGEXP_REPLACE.*?\^\[0-9\]\{15\}\$'.*?\s+\)",
                re.DOTALL,
            ),
        )
        self.assertIn("FROM commercial_users\n  WHERE is_active = TRUE", generate_reporting_statistics.CITY_SQL)
        self.assertIn("FROM commercial_users\n  WHERE is_active = TRUE", generate_reporting_statistics.SUSPECTED_SQL)


if __name__ == "__main__":
    unittest.main()
