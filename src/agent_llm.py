# src/agent_llm.py
import abc
import os
import json
import logging
from dataclasses import dataclass, asdict
from typing import Optional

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
    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None) -> DiagnosisResult:
        pass


class MockAgent(BaseAgent):
    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None) -> DiagnosisResult:
        return DiagnosisResult(0.55, "其他未列明零售业", "5299", "[Mock] 默认兜底数据")


class RealLLMAgent(BaseAgent):
    def __init__(self):
        from openai import OpenAI
        api_key = os.getenv("LLM_API_KEY", "ollama")
        base_url = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1/")
        # 默认回退至您本地的 qwen3.5:9b
        self.model_name = os.getenv("LLM_MODEL_NAME", "qwen3.5:9b")

        if not api_key:
            logger.error("🚨 致命错误：未配置 LLM_API_KEY！")
            self.client = None
        else:
            # 【核心修复】：max_retries=0 严禁 SDK 打断本地模型；timeout=180 给足3分钟推理时间
            self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=180.0)

    def diagnose(self, company_name: str, business_scope: str,
                 original_industry_name: Optional[str] = None) -> DiagnosisResult:
        if not self.client:
            # 返回 -1.0 置信度，代表彻底失败，后续防死循环
            return DiagnosisResult(-1.0, "需人工复核", "", "API配置缺失")

        logger.info(f"[RealLLMAgent] 正在调用大模型 ({self.model_name}) 诊断: {company_name}")

        # 【核心优化】：使用 One-Shot 示例，最符合 Qwen 等本地模型的胃口
        system_prompt = """你是一个国家电网的高级电力客户行业分类专家。
你的任务是：根据企业的【名称】和【经营范围】，推断其最符合《国民经济行业分类》的【行业名称】和【行业代码】。
请务必返回 JSON 格式数据。示例如下：
{
    "match_confidence": 0.85,
    "suggested_industry_name": "通用设备制造业",
    "suggested_industry_code": "3500",
    "diagnosis_explanation": "经营范围包含机械加工特征，推断为设备制造业。"
}"""
        user_prompt = f"请诊断以下企业：\n企业名称：{company_name}\n经营范围：{business_scope}\n原系统参考行业：{original_industry_name or '未知'}"

        try:
            import re
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.1
                # 移除 max_tokens 限制，避免某些本地模型直接输出空白
            )

            content = response.choices[0].message.content
            raw_text = content.strip() if content else ""
            if not raw_text:
                raise ValueError("模型返回了空字符串 (可能显存溢出或生成崩溃)")

            # 正则提取大括号包裹的 JSON
            json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
            clean_json_str = json_match.group(0) if json_match else raw_text
            result_json = json.loads(clean_json_str)

            return DiagnosisResult(
                match_confidence=float(result_json.get("match_confidence", 0.6)),
                suggested_industry_name=str(result_json.get("suggested_industry_name", "")),
                suggested_industry_code=str(result_json.get("suggested_industry_code", "")),
                diagnosis_explanation=str(result_json.get("diagnosis_explanation", "LLM诊断完成"))
            )

        except Exception as e:
            logger.error(f"[RealLLMAgent] API调用异常: {str(e)[:100]}")
            # 返回 -1.0 置信度，表示已尽力但失败，防止流水线死循环无限尝试它
            return DiagnosisResult(-1.0, "需人工复核", "", f"大模型解析失败")


class AgentFactory:
    @staticmethod
    def create_agent() -> BaseAgent:
        from dotenv import load_dotenv
        load_dotenv()
        agent_type = os.getenv("AGENT_TYPE", "mock").lower()
        if agent_type == "real":
            return RealLLMAgent()
        return MockAgent()