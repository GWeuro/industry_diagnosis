import importlib.util
import json
import sys
import tempfile
import types
import unittest
from dataclasses import dataclass
from pathlib import Path


@dataclass
class _Result:
    match_confidence: float = 0.9
    suggested_industry_name: str = "测试行业"
    suggested_industry_code: str = "1000"
    diagnosis_explanation: str = "测试诊断"
    diagnosis_status: str = "正确"
    diagnosis_scenario: str = "场景1"


class _FakeMatcher:
    def __init__(self, data_dir="data"):
        self.calls = 0

    def match(self, *args, **kwargs):
        self.calls += 1
        if self.calls == 2:
            raise KeyboardInterrupt
        return _Result()


class _FakeDB:
    def __init__(self):
        self.fetch_calls = []
        self.updated_ids = []

    def get_diagnosis_progress_counts(self, table_name):
        return {"total_count": 3, "scoped_total_count": 3, "pending_count": 0}

    def get_pending_diagnosis_companies(
        self,
        table_name,
        limit=500,
        include_completed=False,
        after_id=None,
    ):
        self.fetch_calls.append(
            {
                "table_name": table_name,
                "limit": limit,
                "include_completed": include_completed,
                "after_id": after_id,
            }
        )
        return [
            {
                "id": 1,
                "系统匹配企业名称": "企业一",
                "原文件导入名称": "企业一",
                "国标行业门类": "制造业",
                "国标行业大类": "",
                "国标行业中类": "",
                "国标行业小类": "",
                "经营范围": "测试经营范围",
                "国网行业名称候选": "测试行业",
                "国网行业代码候选": "1000",
            },
            {
                "id": 2,
                "系统匹配企业名称": "企业二",
                "原文件导入名称": "企业二",
                "国标行业门类": "制造业",
                "国标行业大类": "",
                "国标行业中类": "",
                "国标行业小类": "",
                "经营范围": "测试经营范围",
                "国网行业名称候选": "测试行业",
                "国网行业代码候选": "1000",
            },
        ]

    def update_single_diagnosis(self, table_name, record_id, result_obj=None, is_empty=False):
        self.updated_ids.append(record_id)


class _FakeProgress:
    def __init__(self, *args, **kwargs):
        pass

    def refresh(self):
        pass

    def set_postfix_str(self, value):
        pass

    def update(self, value):
        pass

    def close(self):
        pass


def _load_pipeline_module():
    fake_src = types.ModuleType("src")
    fake_src.__path__ = []
    fake_matcher_module = types.ModuleType("src.industry_matcher")
    fake_matcher_module.IndustryMatcher = _FakeMatcher
    fake_agent_module = types.ModuleType("src.agent_llm")
    fake_agent_module.LLMBackendError = RuntimeError
    fake_tqdm_module = types.ModuleType("tqdm")
    fake_tqdm_module.tqdm = _FakeProgress

    original_modules = {
        name: sys.modules.get(name)
        for name in ["src", "src.industry_matcher", "src.agent_llm", "tqdm"]
    }
    sys.modules["src"] = fake_src
    sys.modules["src.industry_matcher"] = fake_matcher_module
    sys.modules["src.agent_llm"] = fake_agent_module
    sys.modules["tqdm"] = fake_tqdm_module

    try:
        module_path = Path(__file__).resolve().parents[1] / "src" / "diagnosis_pipeline.py"
        spec = importlib.util.spec_from_file_location("diagnosis_pipeline_for_test", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name, original in original_modules.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


class DiagnosisPipelineTest(unittest.TestCase):
    def test_force_recompute_overwrites_completed_rows_without_global_reset(self):
        diagnosis_pipeline = _load_pipeline_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            pipeline = diagnosis_pipeline.DiagnosisPipeline(data_dir=temp_dir)
            db = _FakeDB()

            with self.assertRaises(KeyboardInterrupt):
                pipeline.run(db, "company_info", force_recompute=True)

            self.assertEqual(db.fetch_calls[0]["include_completed"], True)
            self.assertEqual(db.fetch_calls[0]["after_id"], 0)
            self.assertEqual(db.updated_ids, [1])

            checkpoint = json.loads(pipeline.full_recompute_checkpoint_path.read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["table_name"], "company_info")
            self.assertEqual(checkpoint["last_seen_id"], 1)
            self.assertEqual(checkpoint["processed_count"], 1)

    def test_force_recompute_resumes_from_saved_checkpoint(self):
        diagnosis_pipeline = _load_pipeline_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            pipeline = diagnosis_pipeline.DiagnosisPipeline(data_dir=temp_dir)
            pipeline.full_recompute_checkpoint_path.parent.mkdir(parents=True)
            pipeline.full_recompute_checkpoint_path.write_text(
                json.dumps(
                    {
                        "table_name": "company_info",
                        "last_seen_id": 70,
                        "processed_count": 70,
                    }
                ),
                encoding="utf-8",
            )
            db = _FakeDB()

            with self.assertRaises(KeyboardInterrupt):
                pipeline.run(db, "company_info", force_recompute=True)

            self.assertEqual(db.fetch_calls[0]["after_id"], 70)


if __name__ == "__main__":
    unittest.main()
