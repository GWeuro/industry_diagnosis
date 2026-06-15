# src/agent_llm.py
import abc
import os
import json
import re
import time
from datetime import date
from dataclasses import dataclass, asdict
from typing import Optional

from utils.logger import setup_logger

logger = setup_logger("agent_llm")


class LLMBackendError(RuntimeError):
    """LLM 后端不可用，不能把当前企业误标为已诊断。"""


@dataclass
class DiagnosisResult:
    match_confidence: float
    suggested_industry_name: str
    suggested_industry_code: str
    diagnosis_explanation: str
    diagnosis_status: str = ""
    diagnosis_scenario: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class BaseAgent(abc.ABC):
    @abc.abstractmethod
    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None,
                 diagnosis_context: Optional[dict] = None) -> DiagnosisResult:
        pass


class MockAgent(BaseAgent):
    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None,
                 diagnosis_context: Optional[dict] = None) -> DiagnosisResult:
        status = ""
        scenario = ""
        if diagnosis_context:
            status = str(diagnosis_context.get("expected_status") or "")
            scenario = str(diagnosis_context.get("scenario") or "")
        return DiagnosisResult(0.55, "其他未列明零售业", "5299", "[Mock] 默认兜底数据", status, scenario)


def _build_prompts(
    company_name: str,
    business_scope: str,
    original_industry_name: Optional[str] = None,
    diagnosis_context: Optional[dict] = None,
) -> tuple[str, str]:
    system_prompt = """/no_think
你是一个国家电网的高级电力客户行业分类专家。
你的任务是：根据企业名称、经营范围、国网营销档案行业、天眼查国标行业链，以及前置规则给出的业务场景，判断行业标签诊断结果。
判断优先级：规则上下文结论 > 国网最末级候选 > 天眼查国标行业链 > 企业名称和经营范围。
suggested_industry_name 和 suggested_industry_code 只能来自 state_grid_leaf_candidates；不要编造候选外的国网末级标签，不要返回国标小类名称或国标行业代码。
没有可用国网最末级候选时，suggested_industry_name 和 suggested_industry_code 置为空字符串，diagnosis_status 使用“无法匹配”或“需人工复核”。
诊断状态只能从以下四个值中选择：正确、疑似错误、无法匹配、需人工复核。
diagnosis_explanation 控制在 60 个汉字以内，只写可验证依据，不写推理过程。
diagnosis_explanation 不要使用双引号；如需引用行业名称，直接写行业名称本身。
不要输出思考过程、推理步骤、Markdown 代码块或额外说明；只输出一个紧凑 JSON 对象。
请务必返回 JSON 格式数据，字段必须完整。字段模板如下：
{
    "match_confidence": 0.0,
    "suggested_industry_name": "",
    "suggested_industry_code": "",
    "diagnosis_explanation": "",
    "diagnosis_status": "",
    "diagnosis_scenario": ""
}"""
    context_text = json.dumps(diagnosis_context or {}, ensure_ascii=False)
    user_prompt = (
        f"/no_think\n"
        f"请诊断以下企业：\n"
        f"企业名称：{company_name}\n"
        f"经营范围：{business_scope}\n"
        f"原系统参考行业：{original_industry_name or '未知'}\n"
        f"规则上下文：{context_text}"
    )
    return system_prompt, user_prompt


def _parse_result(raw_text: str) -> DiagnosisResult:
    if not raw_text:
        raise ValueError("模型返回了空字符串")

    json_match = re.search(r'\{.*\}', raw_text.strip(), re.DOTALL)
    clean_json_str = json_match.group(0) if json_match else raw_text.strip()
    try:
        result_json = json.loads(clean_json_str)
    except json.JSONDecodeError:
        result_json = _parse_loose_result_fields(clean_json_str)

    return DiagnosisResult(
        match_confidence=float(result_json.get("match_confidence", 0.6)),
        suggested_industry_name=str(result_json.get("suggested_industry_name", "")),
        suggested_industry_code=str(result_json.get("suggested_industry_code", "")),
        diagnosis_explanation=str(result_json.get("diagnosis_explanation", "LLM诊断完成")),
        diagnosis_status=str(result_json.get("diagnosis_status", "")),
        diagnosis_scenario=str(result_json.get("diagnosis_scenario", "")),
    )


def _parse_loose_result_fields(text: str) -> dict:
    fields = {
        "match_confidence",
        "suggested_industry_name",
        "suggested_industry_code",
        "diagnosis_explanation",
        "diagnosis_status",
        "diagnosis_scenario",
    }
    result = {}
    for line in text.splitlines():
        match = re.match(r'\s*"(?P<key>[^"]+)"\s*:\s*(?P<value>.*?)(?:,\s*)?$', line)
        if not match:
            continue
        key = match.group("key")
        if key not in fields:
            continue
        value = match.group("value").strip()
        if key == "match_confidence":
            number_match = re.search(r'-?\d+(?:\.\d+)?', value)
            if number_match:
                result[key] = float(number_match.group(0))
            continue
        if value.startswith('"'):
            value = value[1:]
        if value.endswith('"'):
            value = value[:-1]
        result[key] = value

    if not any(result.get(key) for key in fields if key != "match_confidence"):
        raise ValueError("模型返回内容无法解析为诊断字段")
    return result


def _failed_result(message: str) -> DiagnosisResult:
    return DiagnosisResult(-1.0, "需人工复核", "", message, "需人工复核", "场景9")


def _is_quota_error(error: object) -> bool:
    text = str(error).lower()
    quota_keywords = [
        "429",
        "quota",
        "rate limit",
        "resource exhausted",
        "resource_exhausted",
        "exceeded",
        "too many requests",
    ]
    return any(keyword in text for keyword in quota_keywords)


def _is_disable_gemini_error(error: object) -> bool:
    text = str(error).lower()
    disable_keywords = [
        "api_key_invalid",
        "api key expired",
        "api key not valid",
        "invalid api key",
        "permission_denied",
        "403",
        "401",
    ]
    return _is_quota_error(error) or any(keyword in text for keyword in disable_keywords)


def _is_timeout_error(error: object) -> bool:
    text = f"{type(error).__name__}: {error}".lower()
    timeout_keywords = [
        "timeout",
        "timed out",
        "readtimeout",
        "apitimeouterror",
    ]
    return any(keyword in text for keyword in timeout_keywords)


def _is_transient_llm_error(error: object) -> bool:
    text = str(error).lower()
    transient_keywords = [
        "model reloaded",
        "model loading",
        "model unloaded",
        "failed to resolve model metadata",
        "channel error",
        "server is busy",
        "service unavailable",
        "temporarily unavailable",
        "502",
        "503",
        "504",
    ]
    return any(keyword in text for keyword in transient_keywords)


def _is_context_length_error(error: object) -> bool:
    text = str(error).lower()
    context_keywords = [
        "greater than the context length",
        "n_keep",
        "n_ctx",
        "context length",
        "maximum context",
    ]
    return any(keyword in text for keyword in context_keywords)


def _is_json_parse_error(error: object) -> bool:
    return isinstance(error, (json.JSONDecodeError, ValueError))


class LocalLLMAgent(BaseAgent):
    def __init__(self):
        from openai import OpenAI
        api_key = os.getenv("LLM_API_KEY", "local")
        base_url = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1/")
        self.model_name = os.getenv("LLM_MODEL_NAME", "qwen3:14b")
        self.timeout = float(os.getenv("LLM_TIMEOUT", "180"))
        self.max_retries = int(os.getenv("LLM_MAX_RETRIES", "2"))
        self.retry_sleep_seconds = float(os.getenv("LLM_RETRY_SLEEP_SECONDS", "5"))
        self.timeout_fallback = os.getenv("LLM_TIMEOUT_FALLBACK", "temporary_mock").strip().lower()
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "1024"))

        if not api_key:
            logger.error("🚨 致命错误：未配置 LLM_API_KEY！")
            self.client = None
        else:
            # 禁用 SDK 内置重试，统一在业务层记录重试与兜底行为。
            self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=self.timeout)
            logger.info(
                "[LocalLLMAgent] 已初始化 base_url=%s, model=%s, timeout=%.1fs, max_retries=%d, max_tokens=%d, timeout_fallback=%s",
                base_url,
                self.model_name,
                self.timeout,
                self.max_retries,
                self.max_tokens,
                self.timeout_fallback,
            )

    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None,
                 diagnosis_context: Optional[dict] = None) -> DiagnosisResult:
        if not self.client:
            # 返回 -1.0 置信度，代表彻底失败，后续防死循环
            return _failed_result("LLM API配置缺失")

        logger.info(f"[LocalLLMAgent] 正在调用本地大模型 ({self.model_name}) 诊断: {company_name}")
        system_prompt, user_prompt = _build_prompts(
            company_name,
            business_scope,
            original_industry_name,
            diagnosis_context,
        )

        last_errorr: Optional[Exception] = None
        last_raw_text = ""
        attempts = max(1, self.max_retries + 1)
        for attempt in range(1, attempts + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.1,
                    max_tokens=self.max_tokens,
                )

                content = response.choices[0].message.content
                raw_text = content.strip() if content else ""
                last_raw_text = raw_text
                return _parse_result(raw_text)

            except Exception as e:
                last_errorr = e
                if _is_json_parse_error(e) and attempt < attempts:
                    logger.warning(
                        "[LocalLLMAgent] 模型返回非合法JSON，准备重试: company=%s, attempt=%d/%d, sleep=%.1fs, error=%s, raw=%s",
                        company_name,
                        attempt,
                        attempts,
                        self.retry_sleep_seconds,
                        str(e)[:120],
                        last_raw_text[:240],
                    )
                    time.sleep(self.retry_sleep_seconds)
                    continue
                if _is_timeout_error(e) and attempt < attempts:
                    logger.warning(
                        "[LocalLLMAgent] 调用超时，准备重试: company=%s, attempt=%d/%d, sleep=%.1fs, error=%s",
                        company_name,
                        attempt,
                        attempts,
                        self.retry_sleep_seconds,
                        str(e)[:120],
                    )
                    time.sleep(self.retry_sleep_seconds)
                    continue
                if _is_transient_llm_error(e) and attempt < attempts:
                    logger.warning(
                        "[LocalLLMAgent] LLM临时不可用，准备重试: company=%s, attempt=%d/%d, sleep=%.1fs, error=%s",
                        company_name,
                        attempt,
                        attempts,
                        self.retry_sleep_seconds,
                        str(e)[:120],
                    )
                    time.sleep(self.retry_sleep_seconds)
                    continue
                break

        if (
            last_errorr
            and (
                _is_timeout_error(last_errorr)
                or _is_json_parse_error(last_errorr)
                or _is_transient_llm_error(last_errorr)
                or _is_context_length_error(last_errorr)
            )
            and self.timeout_fallback == "temporary_mock"
        ):
            if _is_json_parse_error(last_errorr):
                fallback_reason = "LLM 返回非合法JSON"
            elif _is_context_length_error(last_errorr):
                fallback_reason = "LLM 输入超过上下文"
            elif _is_transient_llm_error(last_errorr):
                fallback_reason = "LLM 临时不可用"
            else:
                fallback_reason = "LLM 连续调用超时"
            logger.error(
                "[LocalLLMAgent] %s，当前企业使用临时Mock占位并继续流水线: company=%s, attempts=%d, error=%s, raw=%s",
                fallback_reason,
                company_name,
                attempts,
                str(last_errorr)[:160],
                last_raw_text[:240],
            )
            result = MockAgent().diagnose(
                company_name,
                business_scope,
                original_industry_name,
                diagnosis_context,
            )
            result.match_confidence = -0.5
            result.diagnosis_status = "需人工复核"
            result.diagnosis_scenario = "临时Mock"
            result.diagnosis_explanation = (
                f"[临时Mock-{fallback_reason}] 连续 {attempts} 次调用失败，"
                f"本次使用 Mock 占位；后续模式7会重新抓取该企业。原始错误：{str(last_errorr)[:120]}"
            )
            return result

        logger.error(f"[LocalLLMAgent] API调用异常: {str(last_errorr)[:100]}")
        raise LLMBackendError(f"LLM 调用失败: {str(last_errorr)[:160]}") from last_errorr


# 兼容旧名称，避免其他模块或历史测试引用 RealLLMAgent 时失效。
RealLLMAgent = LocalLLMAgent


class GeminiAgent(BaseAgent):
    def __init__(self):
        self.model_name = os.getenv("GEMINI_MODEL_NAME", "gemini-3-flash-preview")
        self.last_errorr_is_quota = False
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            logger.error("🚨 致命错误：未配置 GEMINI_API_KEY！")
            self.model = None
            return

        import google.generativeai as genai
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(self.model_name)
        logger.info("[GeminiAgent] 已初始化 model=%s", self.model_name)

    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None,
                 diagnosis_context: Optional[dict] = None) -> DiagnosisResult:
        self.last_errorr_is_quota = False
        if not self.model:
            return _failed_result("Gemini API配置缺失")

        logger.info("[GeminiAgent] 正在调用 Gemini (%s) 诊断: %s", self.model_name, company_name)
        system_prompt, user_prompt = _build_prompts(
            company_name,
            business_scope,
            original_industry_name,
            diagnosis_context,
        )
        prompt = f"{system_prompt}\n\n{user_prompt}"

        try:
            try:
                response = self.model.generate_content(
                    prompt,
                    generation_config={
                        "temperature": 0.1,
                        "response_mime_type": "application/json",
                    },
                )
            except TypeError:
                response = self.model.generate_content(
                    prompt,
                    generation_config={"temperature": 0.1},
                )
            return _parse_result((getattr(response, "text", "") or "").strip())
        except Exception as e:
            self.last_errorr_is_quota = _is_disable_gemini_error(e)
            logger.error("[GeminiAgent] API调用异常: %s", str(e)[:160])
            raise LLMBackendError(f"Gemini 调用失败: {str(e)[:160]}") from e


class HybridAgent(BaseAgent):
    """每天优先 Gemini；当日 Gemini 额度/限流失败后自动切换 LocalLLM。"""

    def __init__(self):
        self.gemini = GeminiAgent()
        self.local_llm = LocalLLMAgent()
        self.gemini_disabled_date: Optional[date] = None
        logger.info("[HybridAgent] 已初始化：优先 Gemini，额度/限流后回退 LocalLLM")

    def _gemini_available_today(self) -> bool:
        today = date.today()
        if self.gemini_disabled_date != today:
            self.gemini_disabled_date = None
            return True
        return False

    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None,
                 diagnosis_context: Optional[dict] = None) -> DiagnosisResult:
        if self._gemini_available_today():
            try:
                return self.gemini.diagnose(
                    company_name,
                    business_scope,
                    original_industry_name,
                    diagnosis_context,
                )
            except LLMBackendError:
                if self.gemini.last_errorr_is_quota:
                    self.gemini_disabled_date = date.today()
                    logger.warning("[HybridAgent] Gemini 今日不可用/额度/限流触发，后续自动切换 LocalLLM，明日重新尝试 Gemini")
                else:
                    logger.warning("[HybridAgent] Gemini 本次调用失败，当前企业切换 LocalLLM")

        return self.local_llm.diagnose(
            company_name,
            business_scope,
            original_industry_name,
            diagnosis_context,
        )


class AgentFactory:
    @staticmethod
    def create_agent() -> BaseAgent:
        from dotenv import load_dotenv
        load_dotenv()
        provider = os.getenv("LLM_PROVIDER", os.getenv("AGENT_TYPE", "mock")).lower()
        if provider in {"real", "ollama", "local", "local_llm"}:
            return LocalLLMAgent()
        if provider == "gemini":
            return GeminiAgent()
        if provider == "hybrid":
            return HybridAgent()
        if provider in {"mock", ""}:
            return MockAgent()
        logger.warning("[AgentFactory] 暂不支持 LLM_PROVIDER=%s，回退 MockAgent", provider)
        return MockAgent()
