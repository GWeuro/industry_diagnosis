# src/industry_matcher.py
import csv
import os
import logging
from typing import Optional, Dict

# 【新增】引入 rapidfuzz 算法库
from rapidfuzz import fuzz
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

    def _load_dictionaries(self, data_dir: str) -> None:
        filepath = os.path.join(data_dir, "行业分类及行业代码.csv")
        if not os.path.exists(filepath):
            logger.warning(f"[IndustryMatcher] 字典文件不存在: {filepath}")
            return
        try:
            with open(filepath, mode='r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    name = row.get("行业名称", "").strip()
                    code = row.get("行业代码", "").strip()
                    if name and code:
                        self.sg_name_to_code[name] = code
            logger.info(f"[IndustryMatcher] 成功加载国网行业字典，共 {len(self.sg_name_to_code)} 条。")
        except Exception as e:
            logger.error(f"[IndustryMatcher] 加载字典失败: {e}")

        # 【修改】：新增 current_sg_code 参数
    def match(self, company_name: str, ns_levels: dict, business_scope: str, current_sg_name: str = "",
              current_sg_code: str = "") -> DiagnosisResult:
        logger.info(f"开始诊断企业: {company_name}")

        result_layer_1 = self._match_layer_1(current_sg_name, ns_levels)
        if result_layer_1: return result_layer_1

        result_layer_2 = self._match_layer_2(current_sg_name, ns_levels)
        if result_layer_2: return result_layer_2

        logger.info(f"[{company_name}] 触发第三层匹配 (LLM Agent 诊断)")
        # 【修改】：将 ns_levels 和 current_sg_code 全部塞给第三层大脑
        return self.agent.diagnose(company_name, business_scope, current_sg_name, current_sg_code, ns_levels)

    # =====================================================================
    # 【全新重构】完美契合流程图的第一层：四个层级精确比对
    # =====================================================================
    def _match_layer_1(self, current_sg_name: str, ns_levels: dict) -> Optional[DiagnosisResult]:
        # 如果连原国网名称都没有，无法进行相等比对，直接放行
        if not current_sg_name or current_sg_name in ['nan', 'None', '']:
            return None

        # 遍历国标四个层级（门类、大类、中类、小类）进行精确匹配
        for level, ns_name in ns_levels.items():
            if not ns_name or ns_name in ['nan', 'None', '']:
                continue

            # 任意一级命中（字符串完全相同） -> 判定为正确
            if current_sg_name == ns_name:
                logger.info(f"--> 命中第一层: 精确匹配命中【{level}】")

                # 获取匹配到的国标名称对应的行业代码
                suggested_code = self.sg_name_to_code.get(ns_name, "")

                return DiagnosisResult(
                    match_confidence=1.0,  # 置信度设为: 1.0
                    suggested_industry_name=ns_name,
                    suggested_industry_code=suggested_code,
                    diagnosis_explanation=f"精确匹配命中【{level}】国标名称"  # 完美还原图纸诊断说明
                )

        # 四个层级全都没精确命中，返回 None，放行进入第二层
        return None

    # =====================================================================
    # 【全新实现】完美契合流程图的第二层：字符串相似度匹配算法
    # =====================================================================
    def _match_layer_2(self, current_sg_name: str, ns_levels: dict) -> Optional[DiagnosisResult]:
        # 如果连原国网名称都没有，无法比对，直接扔给第三层 LLM
        if not current_sg_name or current_sg_name in ['nan', 'None']:
            return None

        max_score = 0.0
        best_match_name = ""
        best_match_level = ""

        # 1. 遍历国标四个层级进行计算
        for level, ns_name in ns_levels.items():
            if not ns_name or ns_name in ['nan', 'None', '']:
                continue

            # 2. 使用算法组合
            token_sort = fuzz.token_sort_ratio(current_sg_name, ns_name)
            partial = fuzz.partial_ratio(current_sg_name, ns_name)

            # 3. 综合评分公式：取最高分
            current_score = max(token_sort, partial)

            if current_score > max_score:
                max_score = current_score
                best_match_name = ns_name
                best_match_level = level

        # 4. 分数阈值与判断结果
        if max_score >= 85.0:
            logger.info(f"--> 命中第二层: RapidFuzz 高度相似 (得分:{max_score:.1f}, 匹配层级:{best_match_level})")

            # 5. 置信度线性映射: 分数 85~100 映射到 0.7~0.99
            confidence = 0.7 + (max_score - 85.0) * (0.29 / 15.0)
            confidence = round(confidence, 4)

            # 尝试获取代码（如果没有则为空，待后续完善或不填）
            suggested_code = self.sg_name_to_code.get(best_match_name, "")

            return DiagnosisResult(
                match_confidence=confidence,
                suggested_industry_name=best_match_name,
                suggested_industry_code=suggested_code,
                diagnosis_explanation=f"相似度高度匹配(得分{max_score:.1f})：与国标{best_match_level}【{best_match_name}】相似"
            )

        # 如果分数在 60~84 (中度) 或 <60 (低度)，根据流程图，均不返回结果，而是进入第三层 LLM
        if max_score >= 60.0:
            logger.info(f"  -> 第二层中度相似 (得分:{max_score:.1f})，放行至第三层 LLM 确认。")
        else:
            logger.info(f"  -> 第二层低度相似 (得分:{max_score:.1f})，放行至第三层 LLM 确认。")

        return None