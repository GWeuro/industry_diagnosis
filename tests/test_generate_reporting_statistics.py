import importlib.util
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


if __name__ == "__main__":
    unittest.main()
