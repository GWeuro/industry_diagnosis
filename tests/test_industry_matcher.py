import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "industry_matcher.py"
SPEC = importlib.util.spec_from_file_location("industry_matcher", MODULE_PATH)
industry_matcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(industry_matcher)


class _FakeAgent:
    def diagnose(self, company_name, business_scope, current_name, context):
        return industry_matcher.DiagnosisResult(
            1.0,
            "水力发电",
            "4442",
            "企业主营水力生产，匹配国网末级水力发电标签",
            "正确",
            "场景4",
        )


class IndustryMatcherTest(unittest.TestCase):
    def test_scene4_keeps_non_leaf_current_industry_as_suspected_error(self):
        matcher = industry_matcher.IndustryMatcher.__new__(industry_matcher.IndustryMatcher)
        parent = {
            "code": "4400",
            "name": "电力、热力生产和供应业",
            "norm_name": industry_matcher.IndustryMatcher._normalize_name("电力、热力生产和供应业"),
            "level": 2,
            "is_leaf": False,
            "ancestors": [],
        }
        leaf = {
            "code": "4442",
            "name": "水力发电",
            "norm_name": industry_matcher.IndustryMatcher._normalize_name("水力发电"),
            "level": 4,
            "is_leaf": True,
            "ancestors": [parent],
        }
        parent["chain"] = [leaf, parent]
        leaf["chain"] = [leaf, parent]
        matcher.sg_code_to_nodes = {"4400": [parent], "4442": [leaf]}
        matcher.sg_name_to_nodes = {
            parent["norm_name"]: [parent],
            leaf["norm_name"]: [leaf],
        }
        matcher.sg_leaf_codes = {"4442"}
        matcher.sg_leaf_names = {leaf["norm_name"]}
        matcher.gb_small_name_to_code = {}
        matcher.agent = _FakeAgent()
        matcher.fuzzy_threshold = 85.0

        result = matcher.match(
            "福建省仙游县青龙溪水电工程开发公司",
            {"国标行业大类": "电力、热力生产和供应业", "国标行业中类": "电力生产"},
            "水力发电",
            "电力、热力生产和供应业",
            "4400",
        )

        self.assertEqual(result.diagnosis_scenario, "场景4")
        self.assertEqual(result.suggested_industry_name, "水力发电")
        self.assertEqual(result.suggested_industry_code, "4442")
        self.assertEqual(result.diagnosis_status, "疑似错误")
        self.assertIn("精度不足", result.diagnosis_explanation)


if __name__ == "__main__":
    unittest.main()
