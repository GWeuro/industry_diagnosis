# src/agent_llm.py
import abc
import os
import json
import time
import logging
from dataclasses import dataclass, asdict
from typing import Optional

# ==========================================================
# 【网络代理分流核心配置】
# 允许系统代理正常接管 Gemini 流量，但强制本地 Ollama 流量直连！
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
# ==========================================================

try:
    from utils.logger import get_logger

    logger = get_logger(__name__)
except ImportError:
    logger = logging.getLogger(__name__)
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO)


@dataclass
class DiagnosisResult:
    match_confidence: float
    suggested_industry_name: str
    suggested_industry_code: str
    diagnosis_explanation: str

    def to_dict(self) -> dict:
        return asdict(self)


class BaseAgent(abc.ABC):
    @abc.abstractmethod
    def diagnose(self, company_name: str, business_scope: str, original_industry_name: str, original_industry_code: str,
                 ns_levels: dict) -> DiagnosisResult:
        pass


class MockAgent(BaseAgent):
    def diagnose(self, company_name: str, business_scope: str, original_industry_name: str, original_industry_code: str,
                 ns_levels: dict) -> DiagnosisResult:
        return DiagnosisResult(0.55, "其他未列明零售业", "5299", "[Mock] 测试环境假数据")


class GeminiAgent(BaseAgent):
    """Google Gemini 云端大模型引擎"""

    def __init__(self):
        import google.generativeai as genai

        api_key = os.getenv("GEMINI_API_KEY")
        self.model_name = os.getenv("GEMINI_MODEL_NAME", "gemini-1.5-flash")

        if not api_key:
            logger.error("🚨 Gemini 引擎未配置 GEMINI_API_KEY！")
            self.model = None
        else:
            genai.configure(api_key=api_key)
            self.model = genai.GenerativeModel(
                model_name=self.model_name,
                generation_config={
                    "response_mime_type": "application/json",
                    "temperature": 0.1,
                }
            )

    def diagnose(self, company_name: str, business_scope: str, original_industry_name: str, original_industry_code: str,
                 ns_levels: dict) -> DiagnosisResult:
        if not self.model: return DiagnosisResult(-1.0, "需人工复核", "", "Gemini配置缺失")

        logger.info(f"☁️ [Gemini 引擎] 正在诊断: {company_name}")

        ns_str = f"门类:{ns_levels.get('门类')} | 大类:{ns_levels.get('大类')} | 中类:{ns_levels.get('中类')} | 小类:{ns_levels.get('小类')}"

        prompt = f"""你是一个国家电网的高级电力客户行业分类专家。
任务：判断【国网行业标签】是否与【国标四级行业信息】一致。
判断维度：
1. 行业大方向是否一致（如都是制造业、都是农业）
2. 国网标签是否是国标标签的合理上级分类
3. 国网标签是否与国标标签存在明显行业跨度

必须严格返回 JSON 格式数据，包含以下五个字段：
1. "is_correct": 布尔值 (true或false)，判定两者是否一致。如果无法判断，也填 false。
2. "match_confidence": 浮点数 (0.0 到 0.99)。如果判定为正确，给予较高置信度；若明显错误，给予较低置信度；无法判断填 0.0。
3. "suggested_industry_name": 建议填写的正确行业名称（若is_correct为true，填原国网名称即可；若为疑似错误，填写你建议的新名称；无法判断填"需人工复核"）。
4. "suggested_industry_code": 建议填写的正确行业代码（同上）。
5. "diagnosis_explanation": 诊断说明（解释判断原因，若无法判断必须说明理由），50字以内。

待诊断企业输入信息：
企业名称：{company_name}
经营范围：{business_scope}
国网行业名称：{original_industry_name or '缺失'}
国网行业代码：{original_industry_code or '缺失'}
国标四级行业名称：{ns_str}
"""
        # 修改为 1 次重试，只要报错立刻降级到本地 Ollama
        max_retries = 1
        base_delay = 5.0

        for attempt in range(max_retries):
            try:
                response = self.model.generate_content(prompt)
                if not response.text: raise ValueError("返回空数据")

                result_json = json.loads(response.text)

                confidence = float(result_json.get("match_confidence", 0.0))
                s_name = str(result_json.get("suggested_industry_name", ""))
                s_code = str(result_json.get("suggested_industry_code", ""))
                explanation = str(result_json.get("diagnosis_explanation", "LLM诊断完成"))
                is_correct = result_json.get("is_correct", False)

                # 图纸要求结果处理逻辑：
                if confidence <= 0.01:
                    s_name = "需人工复核"
                    explanation = "[无法判断] " + explanation
                elif is_correct:
                    s_name = original_industry_name if original_industry_name else s_name
                    s_code = original_industry_code if original_industry_code else s_code

                return DiagnosisResult(
                    match_confidence=confidence,
                    suggested_industry_name=s_name,
                    suggested_industry_code=s_code,
                    diagnosis_explanation=explanation
                )

            except Exception as e:
                error_msg = str(e)
                if "429" in error_msg or "quota" in error_msg.lower():
                    if attempt < max_retries - 1:
                        time.sleep(base_delay * (2 ** attempt))
                        continue
                    else:
                        logger.error(f"❌ [Gemini] 额度已达到物理上限或彻底限流！")
                        return DiagnosisResult(-1.0, "需人工复核", "", "API限流或额度超限")
                else:
                    logger.error(f"❌ [Gemini] 调用异常: {error_msg[:100]}")
                    return DiagnosisResult(-1.0, "需人工复核", "", f"解析异常")


class OllamaAgent(BaseAgent):
    """本地 Ollama 开源大模型引擎"""

    def __init__(self):
        from openai import OpenAI

        api_key = os.getenv("OLLAMA_API_KEY", "ollama")
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1/")
        self.model_name = os.getenv("OLLAMA_MODEL_NAME", "qwen3.5:9b")

        # 纯净初始化（由顶层 NO_PROXY 保护不走代理）
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            max_retries=0,
            timeout=600.0
        )

    # 【核心修改】：同步接收最新的 5 个参数
    def diagnose(self, company_name: str, business_scope: str, original_industry_name: str, original_industry_code: str,
                 ns_levels: dict) -> DiagnosisResult:
        if not self.client: return DiagnosisResult(-1.0, "需人工复核", "", "Ollama配置缺失")

        logger.info(f"💻 [本地 Qwen 引擎] 正在诊断: {company_name}")

        ns_str = f"门类:{ns_levels.get('门类')} | 大类:{ns_levels.get('大类')} | 中类:{ns_levels.get('中类')} | 小类:{ns_levels.get('小类')}"

        # 【核心重构】：与 Gemini 保持绝对一致的图纸级 Prompt 和输出结构
        system_prompt = """你是一个国家电网的高级电力客户行业分类专家。
任务：判断【国网行业标签】是否与【国标四级行业信息】一致。
判断维度：
1. 行业大方向是否一致（如都是制造业、都是农业）
2. 国网标签是否是国标标签的合理上级分类
3. 国网标签是否与国标标签存在明显行业跨度

必须严格返回 JSON 格式数据，包含以下五个字段：
{
  "is_correct": true或false,
  "match_confidence": 浮点数 (0.0 到 0.99),
  "suggested_industry_name": "建议名称",
  "suggested_industry_code": "建议代码",
  "diagnosis_explanation": "原因说明，50字以内"
}"""

        user_prompt = f"""待诊断企业输入信息：
企业名称：{company_name}
经营范围：{business_scope}
国网行业名称：{original_industry_name or '缺失'}
国网行业代码：{original_industry_code or '缺失'}
国标四级行业名称：{ns_str}"""

        try:
            import re
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.1
            )

            content = response.choices[0].message.content
            raw_text = content.strip() if content else ""
            if not raw_text: raise ValueError("本地模型生成了空字符串")

            json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
            clean_json_str = json_match.group(0) if json_match else raw_text
            result_json = json.loads(clean_json_str)

            # 【严格后处理】：与 Gemini 完全一致的兜底和数据映射
            confidence = float(result_json.get("match_confidence", 0.0))
            s_name = str(result_json.get("suggested_industry_name", ""))
            s_code = str(result_json.get("suggested_industry_code", ""))
            explanation = str(result_json.get("diagnosis_explanation", "本地LLM诊断完成"))
            is_correct = result_json.get("is_correct", False)

            if confidence <= 0.01:
                s_name = "需人工复核"
                explanation = "[无法判断] " + explanation
            elif is_correct:
                s_name = original_industry_name if original_industry_name else s_name
                s_code = original_industry_code if original_industry_code else s_code

            return DiagnosisResult(
                match_confidence=confidence,
                suggested_industry_name=s_name,
                suggested_industry_code=s_code,
                diagnosis_explanation=explanation
            )

        except Exception as e:
            logger.error(f"❌ [本地 Qwen 引擎] 调用异常: {str(e)[:100]}")
            return DiagnosisResult(-1.0, "需人工复核", "", f"本地模型解析失败")


class HybridAgent(BaseAgent):
    """
    终极架构：主备降级引擎
    优先使用 Gemini，若 Gemini 触发 429 报错或死锁，自动降级为本地 Ollama
    """

    def __init__(self):
        self.primary_agent = GeminiAgent()
        self.fallback_agent = OllamaAgent()

    def diagnose(self, company_name: str, business_scope: str, original_industry_name: str, original_industry_code: str,
                 ns_levels: dict) -> DiagnosisResult:
        # 先试主引擎
        result = self.primary_agent.diagnose(company_name, business_scope, original_industry_name,
                                             original_industry_code, ns_levels)

        # 如果主引擎失败（返回 -1.0），说明额度爆了或触发异常
        if result.match_confidence == -1.0:
            logger.warning(f"🔄 触发主备切换逻辑！云端额度耗尽，自动降级调用本地模型继续处理...")
            return self.fallback_agent.diagnose(company_name, business_scope, original_industry_name,
                                                original_industry_code, ns_levels)

        return result


class AgentFactory:
    """智能体工厂：根据环境变量动态挂载引擎"""

    @staticmethod
    def create_agent() -> BaseAgent:
        from dotenv import load_dotenv
        load_dotenv()

        provider = os.getenv("LLM_PROVIDER", "mock").lower()

        if provider == "gemini":
            logger.info("⚙️  [AgentFactory] 核心路由就绪：已挂载 ☁️ Gemini 云端引擎")
            return GeminiAgent()
        elif provider == "ollama":
            logger.info("⚙️  [AgentFactory] 核心路由就绪：已挂载 💻 Ollama 本地开源引擎")
            return OllamaAgent()
        elif provider == "hybrid":
            logger.info("⚙️  [AgentFactory] 核心路由就绪：已挂载 🛡️ 主备降级引擎 (Gemini 主 -> Ollama 备)")
            return HybridAgent()
        else:
            logger.info("⚙️  [AgentFactory] 核心路由就绪：已挂载 🧪 Mock 模拟引擎")
            return MockAgent()