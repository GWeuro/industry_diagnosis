import unittest
import importlib.util
import tempfile
from zipfile import ZipFile
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "reporting_statistics.py"
SPEC = importlib.util.spec_from_file_location("reporting_statistics", MODULE_PATH)
reporting_statistics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reporting_statistics)

STATUS_COLUMNS = reporting_statistics.STATUS_COLUMNS
build_category_statistics = reporting_statistics.build_category_statistics
build_city_statistics = reporting_statistics.build_city_statistics
normalize_category = reporting_statistics.normalize_category
normalize_city_name = reporting_statistics.normalize_city_name
normalize_diagnosis_status_for_reporting = reporting_statistics.normalize_diagnosis_status_for_reporting
filter_rows_with_valid_enterprise_certificate = reporting_statistics.filter_rows_with_valid_enterprise_certificate
build_state_grid_paths = reporting_statistics.build_state_grid_paths
compare_state_grid_paths = reporting_statistics.compare_state_grid_paths
write_xlsx = reporting_statistics.write_xlsx


class ReportingStatisticsTest(unittest.TestCase):
    def test_normalize_category_maps_empty_to_unprovided_and_long_tail_to_other(self):
        self.assertEqual(normalize_category(""), "国标门类缺失")
        self.assertEqual(normalize_category(None), "国标门类缺失")
        self.assertEqual(normalize_category("制造业"), "制造业")
        self.assertEqual(normalize_category("教育"), "其他")

    def test_build_category_statistics_uses_fixed_order_and_status_columns(self):
        rows = [
            {"国标行业门类": "制造业", "diagnosis_status": "正确"},
            {"国标行业门类": "制造业", "diagnosis_status": "疑似错误"},
            {"国标行业门类": "制造业", "diagnosis_status": "疑似错误", "suggested_industry_name": "需人工复核", "suggested_industry_code": ""},
            {"国标行业门类": "", "diagnosis_status": "需人工复核"},
            {"国标行业门类": "教育", "diagnosis_status": "无法匹配"},
        ]

        stats = build_category_statistics(rows)

        self.assertEqual(stats[0]["国标门类"], "制造业")
        self.assertEqual(stats[0]["企业数量"], 3)
        self.assertEqual(stats[0]["正确"], 1)
        self.assertEqual(stats[0]["疑似错误"], 1)
        self.assertEqual(stats[0]["需人工复核"], 1)
        self.assertEqual(stats[1]["国标门类"], "国标门类缺失")
        self.assertEqual(stats[1]["需人工复核"], 1)
        self.assertEqual(stats[-1]["国标门类"], "其他")
        self.assertEqual(stats[-1]["无法匹配"], 1)
        for status in STATUS_COLUMNS:
            self.assertIn(status, stats[0])

    def test_normalize_status_treats_blank_suggestion_suspected_as_manual_review(self):
        self.assertEqual(
            normalize_diagnosis_status_for_reporting(
                {"diagnosis_status": "疑似错误", "suggested_industry_name": "需人工复核", "suggested_industry_code": ""}
            ),
            "需人工复核",
        )
        self.assertEqual(
            normalize_diagnosis_status_for_reporting(
                {"diagnosis_status": "疑似错误", "suggested_industry_name": "", "suggested_industry_code": ""}
            ),
            "需人工复核",
        )
        self.assertEqual(
            normalize_diagnosis_status_for_reporting(
                {"diagnosis_status": "疑似错误", "suggested_industry_name": "制鞋业", "suggested_industry_code": "1950"}
            ),
            "疑似错误",
        )

    def test_filters_reporting_rows_to_valid_enterprise_certificates(self):
        rows = [
            {"企业名称": "企业A", "统一社会信用代码": "91350121666893626B"},
            {"企业名称": "个人A", "统一社会信用代码": "350582197803212917"},
            {"企业名称": "村委会", "统一社会信用代码": "54350181B2347097XY"},
            {"企业名称": "机关单位", "统一社会信用代码": "11350181003685674X"},
            {"企业名称": "空证照", "统一社会信用代码": ""},
            {"企业名称": "旧照企业", "统一社会信用代码": "123456789012345"},
        ]

        filtered = filter_rows_with_valid_enterprise_certificate(rows)

        self.assertEqual([row["企业名称"] for row in filtered], ["企业A", "旧照企业"])

    def test_build_city_statistics_cleans_company_prefix_and_sorts_by_count(self):
        rows = [
            {"地市": "国网福建省电力有限公司泉州供电公司", "diagnosis_status": "正确"},
            {"地市": "国网福建省电力有限公司泉州供电公司", "diagnosis_status": "疑似错误"},
            {"地市": "国网福建省电力有限公司福州供电公司", "diagnosis_status": "需人工复核"},
            {"地市": "", "diagnosis_status": "无法匹配"},
        ]

        stats = build_city_statistics(rows)

        self.assertEqual(normalize_city_name("国网福建省电力有限公司厦门供电公司"), "厦门")
        self.assertEqual(stats[0]["地市"], "泉州")
        self.assertEqual(stats[0]["企业数量"], 2)
        self.assertEqual(stats[0]["正确"], 1)
        self.assertEqual(stats[0]["疑似错误"], 1)
        self.assertEqual(stats[1]["地市"], "福州")
        self.assertEqual(stats[-1]["地市"], "未匹配地市")
        self.assertEqual(stats[-1]["无法匹配"], 1)

    def test_write_xlsx_creates_two_sheet_workbook(self):
        category_rows = [{"国标门类": "制造业", "企业数量": 1, "正确": 1, "疑似错误": 0, "需人工复核": 0, "无法匹配": 0}]
        city_rows = [{"地市": "福州", "企业数量": 1, "正确": 0, "疑似错误": 1, "需人工复核": 0, "无法匹配": 0}]

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_path = Path(tmp_dir) / "stats.xlsx"
            write_xlsx(output_path, {"国标门类统计": category_rows, "地市统计": city_rows})

            with ZipFile(output_path) as zf:
                self.assertIsNone(zf.testzip())
                workbook_xml = zf.read("xl/workbook.xml").decode("utf-8")
                self.assertIn("国标门类统计", workbook_xml)
                self.assertIn("地市统计", workbook_xml)
                self.assertIn("xl/worksheets/sheet1.xml", zf.namelist())
                self.assertIn("xl/worksheets/sheet2.xml", zf.namelist())

    def test_compare_state_grid_paths_reports_first_difference_from_reversed_business_levels(self):
        rows = [
            {
                "一级行业代码": "",
                "一级行业": "",
                "二级行业代码": "1950",
                "二级行业": "制鞋业",
                "三级行业代码": "1900",
                "三级行业": "7.皮革、毛皮、羽毛及其制品和制鞋业",
                "四级行业代码": "C000",
                "四级行业": "（二） 制造业",
                "五级行业代码": "GG00",
                "五级行业": "二、工业",
                "六级行业代码": "AAAA",
                "六级行业": "全社会用电总计",
            },
            {
                "一级行业代码": "",
                "一级行业": "",
                "二级行业代码": "0110",
                "二级行业": "谷物及其他作物的种植",
                "三级行业代码": "0100",
                "三级行业": "1.农业",
                "四级行业代码": "",
                "四级行业": "",
                "五级行业代码": "A000",
                "五级行业": "一、农、林、牧、渔业",
                "六级行业代码": "AAAA",
                "六级行业": "全社会用电总计",
            },
        ]
        paths = build_state_grid_paths(rows)

        result = compare_state_grid_paths(
            {"当前行业代码": "1950", "当前行业名称": "制鞋业", "建议行业代码": "0110", "建议行业名称": "谷物及其他作物的种植"},
            paths,
        )

        self.assertEqual(result["共同上级行业"], "")
        self.assertEqual(result["首个不一致层级"], "一级行业")
        self.assertEqual(result["国网层级比对说明"], "一级行业开始不一致")
        self.assertEqual(
            result["原国网行业路径"],
            "二、工业 > （二） 制造业 > 7.皮革、毛皮、羽毛及其制品和制鞋业 > 制鞋业",
        )
        self.assertEqual(
            result["建议国网行业路径"],
            "一、农、林、牧、渔业 > 1.农业 > 谷物及其他作物的种植",
        )

    def test_compare_state_grid_paths_explains_blank_suggestion_as_manual_review(self):
        rows = [
            {
                "一级行业代码": "",
                "一级行业": "",
                "二级行业代码": "1950",
                "二级行业": "制鞋业",
                "三级行业代码": "1900",
                "三级行业": "7.皮革、毛皮、羽毛及其制品和制鞋业",
                "四级行业代码": "C000",
                "四级行业": "（二） 制造业",
                "五级行业代码": "GG00",
                "五级行业": "二、工业",
                "六级行业代码": "AAAA",
                "六级行业": "全社会用电总计",
            }
        ]
        paths = build_state_grid_paths(rows)

        result = compare_state_grid_paths(
            {"当前行业代码": "1950", "当前行业名称": "制鞋业", "建议行业代码": "", "建议行业名称": "需人工复核"},
            paths,
        )

        self.assertEqual(result["首个不一致层级"], "无法比对")
        self.assertEqual(result["国网层级比对说明"], "建议行业为空，需人工复核后再比对")
        self.assertIn("制鞋业", result["原国网行业路径"])

    def test_compare_state_grid_paths_treats_missing_leaf_level_as_fully_equal(self):
        rows = [
            {
                "一级行业代码": "",
                "一级行业": "",
                "二级行业代码": "3490",
                "二级行业": "铸造及其他金属制品制造",
                "三级行业代码": "3400",
                "三级行业": "21.金属制品业",
                "四级行业代码": "C000",
                "四级行业": "（二） 制造业",
                "五级行业代码": "GG00",
                "五级行业": "二、工业",
                "六级行业代码": "AAAA",
                "六级行业": "全社会用电总计",
            }
        ]
        paths = build_state_grid_paths(rows)

        result = compare_state_grid_paths(
            {"当前行业代码": "3490", "当前行业名称": "铸造及其他金属制品制造", "建议行业代码": "3490", "建议行业名称": "铸造及其他金属制品制造"},
            paths,
        )

        self.assertEqual(result["首个不一致层级"], "完全一致")
        self.assertEqual(result["国网层级比对说明"], "原分类与建议分类在国网行业路径上完全一致")


if __name__ == "__main__":
    unittest.main()
