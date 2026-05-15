import importlib.util
import os
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "agent_llm.py"
SPEC = importlib.util.spec_from_file_location("agent_llm", MODULE_PATH)
agent_llm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(agent_llm)


class _FakeMessage:
    def __init__(self, content=None):
        self.content = content or '{"match_confidence":0.8,"suggested_industry_name":"制鞋业","suggested_industry_code":"1950","diagnosis_explanation":"测试","diagnosis_status":"疑似错误","diagnosis_scenario":"场景2"}'


class _FakeChoice:
    def __init__(self, content=None):
        self.message = _FakeMessage(content)


class _FakeResponse:
    def __init__(self, content=None):
        self.choices = [_FakeChoice(content)]


class _FakeCompletions:
    def __init__(self, contents=None):
        self.kwargs = None
        self.contents = list(contents or [])
        self.call_count = 0

    def create(self, **kwargs):
        self.kwargs = kwargs
        self.call_count += 1
        content = self.contents.pop(0) if self.contents else None
        if isinstance(content, Exception):
            raise content
        return _FakeResponse(content)


class _FakeClient:
    def __init__(self, contents=None):
        self.chat = type("Chat", (), {"completions": _FakeCompletions(contents)})()


class LocalLLMAgentTest(unittest.TestCase):
    def test_build_prompts_disable_thinking_and_require_compact_json(self):
        system_prompt, user_prompt = agent_llm._build_prompts(
            "测试企业",
            "鞋面加工",
            "未知",
            {"scenario": "场景2"},
        )

        self.assertIn("/no_think", system_prompt)
        self.assertIn("不要输出思考过程", system_prompt)
        self.assertIn("只输出一个紧凑 JSON 对象", system_prompt)
        self.assertIn("/no_think", user_prompt)

    def test_build_prompts_constrain_candidates_and_avoid_example_bias(self):
        system_prompt, _ = agent_llm._build_prompts("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertIn("规则上下文结论 > 国网最末级候选 > 天眼查国标行业链 > 企业名称和经营范围", system_prompt)
        self.assertIn("suggested_industry_name 和 suggested_industry_code 只能来自 state_grid_leaf_candidates", system_prompt)
        self.assertIn("没有可用国网最末级候选", system_prompt)
        self.assertIn("diagnosis_explanation 控制在 60 个汉字以内", system_prompt)
        self.assertIn("diagnosis_explanation 不要使用双引号", system_prompt)
        self.assertNotIn("其他未列明通用设备制造业", system_prompt)
        self.assertNotIn("35B9", system_prompt)

    def test_build_prompts_keeps_overlong_business_scope_for_larger_context_retry(self):
        long_scope = "开头经营范围。" + ("许可项目；一般项目；" * 500) + "结尾经营范围。"

        _, user_prompt = agent_llm._build_prompts(
            "测试企业",
            long_scope,
            "未知",
            {"scenario": "场景2"},
        )

        self.assertIn(long_scope, user_prompt)
        self.assertIn("开头经营范围", user_prompt)
        self.assertIn("结尾经营范围", user_prompt)
        self.assertNotIn("[经营范围过长已截断", user_prompt)

    def test_local_llm_request_limits_completion_tokens(self):
        old_max_tokens = os.environ.get("LLM_MAX_TOKENS")
        os.environ["LLM_MAX_TOKENS"] = "384"
        try:
            client = _FakeClient()
            agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
            agent.client = client
            agent.model_name = "qwen/qwen3.5-9b"
            agent.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "512"))
            agent.max_retries = 0
            agent.retry_sleep_seconds = 0
            agent.timeout_fallback = "temporary_mock"

            result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

            kwargs = client.chat.completions.kwargs
            self.assertEqual(kwargs["max_tokens"], 384)
            self.assertEqual(kwargs["temperature"], 0.1)
            self.assertEqual(result.suggested_industry_code, "1950")
        finally:
            if old_max_tokens is None:
                os.environ.pop("LLM_MAX_TOKENS", None)
            else:
                os.environ["LLM_MAX_TOKENS"] = old_max_tokens

    def test_local_llm_retries_when_response_json_is_truncated(self):
        client = _FakeClient([
            '{"match_confidence":0.8,"diagnosis_explanation":"截断',
            '{"match_confidence":0.7,"suggested_industry_name":"制鞋业","suggested_industry_code":"1950","diagnosis_explanation":"重试成功","diagnosis_status":"疑似错误","diagnosis_scenario":"场景2"}',
        ])
        agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
        agent.client = client
        agent.model_name = "qwen/qwen3.5-9b"
        agent.max_tokens = 512
        agent.max_retries = 1
        agent.retry_sleep_seconds = 0
        agent.timeout_fallback = "temporary_mock"

        result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertEqual(client.chat.completions.call_count, 2)
        self.assertEqual(result.diagnosis_explanation, "重试成功")
        self.assertEqual(result.suggested_industry_code, "1950")

    def test_local_llm_retries_when_lm_studio_reloads_model(self):
        client = _FakeClient([
            RuntimeError("Error code: 400 - {'error': 'Model reloaded.'}"),
            '{"match_confidence":0.7,"suggested_industry_name":"制鞋业","suggested_industry_code":"1950","diagnosis_explanation":"重试成功","diagnosis_status":"疑似错误","diagnosis_scenario":"场景2"}',
        ])
        agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
        agent.client = client
        agent.model_name = "qwen/qwen3.5-9b"
        agent.max_tokens = 512
        agent.max_retries = 1
        agent.retry_sleep_seconds = 0
        agent.timeout_fallback = "temporary_mock"

        result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertEqual(client.chat.completions.call_count, 2)
        self.assertEqual(result.diagnosis_explanation, "重试成功")
        self.assertEqual(result.suggested_industry_code, "1950")

    def test_local_llm_retries_when_lm_studio_channel_breaks(self):
        client = _FakeClient([
            RuntimeError("Error: Channel Error"),
            '{"match_confidence":0.7,"suggested_industry_name":"制鞋业","suggested_industry_code":"1950","diagnosis_explanation":"重试成功","diagnosis_status":"疑似错误","diagnosis_scenario":"场景2"}',
        ])
        agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
        agent.client = client
        agent.model_name = "qwen/qwen3.5-9b"
        agent.max_tokens = 512
        agent.max_retries = 1
        agent.retry_sleep_seconds = 0
        agent.timeout_fallback = "temporary_mock"

        result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertEqual(client.chat.completions.call_count, 2)
        self.assertEqual(result.diagnosis_explanation, "重试成功")
        self.assertEqual(result.suggested_industry_code, "1950")

    def test_local_llm_retries_when_lm_studio_model_metadata_is_unavailable(self):
        client = _FakeClient([
            RuntimeError("Error code: 500 - {'error': {'message': 'Failed to resolve model metadata for qwen/qwen3.5-9b.', 'type': 'internal_error'}}"),
            '{"match_confidence":0.7,"suggested_industry_name":"制鞋业","suggested_industry_code":"1950","diagnosis_explanation":"重试成功","diagnosis_status":"疑似错误","diagnosis_scenario":"场景2"}',
        ])
        agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
        agent.client = client
        agent.model_name = "qwen/qwen3.5-9b"
        agent.max_tokens = 512
        agent.max_retries = 1
        agent.retry_sleep_seconds = 0
        agent.timeout_fallback = "temporary_mock"

        result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertEqual(client.chat.completions.call_count, 2)
        self.assertEqual(result.diagnosis_explanation, "重试成功")
        self.assertEqual(result.suggested_industry_code, "1950")

    def test_local_llm_returns_temporary_mock_when_prompt_exceeds_context(self):
        client = _FakeClient([
            RuntimeError("Error code: 400 - {'error': 'The number of tokens to keep from the initial prompt is greater than the context length (n_keep: 4167>= n_ctx: 4096).'}"),
        ])
        agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
        agent.client = client
        agent.model_name = "qwen/qwen3.5-9b"
        agent.max_tokens = 512
        agent.max_retries = 1
        agent.retry_sleep_seconds = 0
        agent.timeout_fallback = "temporary_mock"

        result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertEqual(client.chat.completions.call_count, 1)
        self.assertEqual(result.match_confidence, -0.5)
        self.assertEqual(result.diagnosis_status, "需人工复核")
        self.assertEqual(result.diagnosis_scenario, "临时Mock")
        self.assertIn("LLM 输入超过上下文", result.diagnosis_explanation)

    def test_parse_result_accepts_unescaped_quotes_inside_explanation(self):
        raw_text = """{
    "match_confidence": 1.0,
    "suggested_industry_name": "纺织、服装及家庭用品批发",
    "suggested_industry_code": "6330",
    "diagnosis_explanation": "依据规则，优先采纳国网最末级候选"纺织、服装及家庭用品批发"(6330)，匹配度100%。",
    "diagnosis_status": "正确",
    "diagnosis_scenario": "场景2"
}"""

        result = agent_llm._parse_result(raw_text)

        self.assertEqual(result.match_confidence, 1.0)
        self.assertEqual(result.suggested_industry_name, "纺织、服装及家庭用品批发")
        self.assertEqual(result.suggested_industry_code, "6330")
        self.assertEqual(result.diagnosis_status, "正确")
        self.assertEqual(result.diagnosis_scenario, "场景2")
        self.assertIn('"纺织、服装及家庭用品批发"', result.diagnosis_explanation)

    def test_local_llm_returns_temporary_mock_when_json_parse_retries_exhausted(self):
        client = _FakeClient([
            '{"match_confidence":0.8,"diagnosis_explanation":"截断',
            '{"match_confidence":0.7,"diagnosis_explanation":"仍然截断',
        ])
        agent = agent_llm.LocalLLMAgent.__new__(agent_llm.LocalLLMAgent)
        agent.client = client
        agent.model_name = "qwen/qwen3.5-9b"
        agent.max_tokens = 512
        agent.max_retries = 1
        agent.retry_sleep_seconds = 0
        agent.timeout_fallback = "temporary_mock"

        result = agent.diagnose("测试企业", "鞋面加工", "未知", {"scenario": "场景2"})

        self.assertEqual(client.chat.completions.call_count, 2)
        self.assertEqual(result.match_confidence, -0.5)
        self.assertEqual(result.diagnosis_status, "需人工复核")
        self.assertEqual(result.diagnosis_scenario, "临时Mock")
        self.assertIn("LLM 返回非合法JSON", result.diagnosis_explanation)


if __name__ == "__main__":
    unittest.main()
