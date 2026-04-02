# src/industry_matcher.py
import csv
import os
import logging
from typing import Optional, Dict, Tuple

# 引入我们刚刚建好的 Agent 模块
from src.agent_llm import AgentFactory, DiagnosisResult

try:
    from utils.logger import get_logger

    logger = get_logger(__name__)
except ImportError:
    logger = logging.getLogger(__name__)
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO)


class IndustryMatcher:
    """
    国网行业标签核心匹配器 (三层匹配逻辑)
    """

    def __init__(self, data_dir: str = "data"):
        self.sg_name_to_code: Dict[str, str] = {}
        self.agent = AgentFactory.create_agent()
        self._load_dictionaries(data_dir)

        self.keyword_rules: Dict[str, Tuple[str, str]] = {
            "防洪": ("防洪除涝设施管理", "7910"),
            "充电桩": ("充换电服务业", "6561"),
            "建筑": ("房屋建筑业", "4710"),
            "粮食": ("谷物磨制", "1310"),
            "铸造": ("铸造及其他金属制品制造", "3490")
        }

    def _load_dictionaries(self, data_dir: str) -> None:
        filepath = os.path.join(data_dir, "行业分类及行业代码.csv")
        if not os.path.exists(filepath):
            logger.warning(f"[IndustryMatcher] 字典文件不存在: {filepath}。第一层匹配可能失效，请确保文件路径正确。")
            return

        try:
            with open(filepath, mode='r', encoding='utf-8-sig') as f:  # 建议加 -sig 兼容带 BOM 的 CSV
                reader = csv.DictReader(f)
                count = 0
                for row in reader:
                    name = row.get("行业名称", "").strip()
                    code = row.get("行业代码", "").strip()
                    if name and code:
                        self.sg_name_to_code[name] = code
                        count += 1
            logger.info(f"[IndustryMatcher] 成功加载国网行业字典，共 {count} 条条目。")
        except Exception as e:
            logger.error(f"[IndustryMatcher] 加载字典文件失败: {e}")

    def match(self, company_name: str, tianyancha_industry: str, business_scope: str,
              current_sg_name: str = "") -> DiagnosisResult:
        logger.info(f"开始诊断企业: {company_name}")

        result_layer_1 = self._match_layer_1(tianyancha_industry)
        if result_layer_1: return result_layer_1

        result_layer_2 = self._match_layer_2(business_scope)
        if result_layer_2: return result_layer_2

        logger.info(f"[{company_name}] 触发第三层匹配 (LLM Agent 诊断)")
        return self.agent.diagnose(company_name, business_scope, current_sg_name)

    def _match_layer_1(self, tianyancha_industry: str) -> Optional[DiagnosisResult]:
        if not tianyancha_industry: return None
        matched_code = self.sg_name_to_code.get(tianyancha_industry.strip())
        if matched_code:
            logger.info("--> 命中第一层: 字典精确匹配")
            return DiagnosisResult(1.0, tianyancha_industry, matched_code, f"精确匹配：精确命中【{tianyancha_industry}】")
        return None

    def _match_layer_2(self, business_scope: str) -> Optional[DiagnosisResult]:
        if not business_scope: return None
        for keyword, (suggested_name, suggested_code) in self.keyword_rules.items():
            if keyword in business_scope:
                logger.info(f"--> 命中第二层: 关键字规则匹配 (特征词: {keyword})")
                return DiagnosisResult(0.85, suggested_name, suggested_code,
                                       f"相似度匹配：经营范围包含特征词【{keyword}】")
        return None