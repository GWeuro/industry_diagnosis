# src/industry_matcher.py
import csv
import os
from typing import Dict, List, Optional, Set, Tuple

from rapidfuzz import fuzz

from config.database import FUZZY_THRESHOLD
from src.agent_llm import AgentFactory, DiagnosisResult
from utils.logger import setup_logger

logger = setup_logger("industry_matcher")


class IndustryMatcher:
    """
    国网行业标签核心匹配器 (三层匹配逻辑)
    """

    def __init__(self, data_dir: str = "data", fuzzy_threshold: Optional[float] = None):
        self.sg_name_to_codes: Dict[str, Set[str]] = {}
        self.sg_code_to_entry: Dict[str, Dict[str, str]] = {}
        self.agent = AgentFactory.create_agent()
        self.fuzzy_threshold = float(
            FUZZY_THRESHOLD if fuzzy_threshold is None else fuzzy_threshold
        )
        self._load_dictionaries(data_dir)
        logger.info(
            "[IndustryMatcher] 初始化完成: data_dir=%s, fuzzy_threshold=%.1f",
            data_dir,
            self.fuzzy_threshold,
        )

    def _load_dictionaries(self, data_dir: str) -> None:
        filepath = os.path.join(data_dir, "行业分类及行业代码.csv")
        if not os.path.exists(filepath):
            logger.warning(f"[IndustryMatcher] 字典文件不存在: {filepath}。第一层匹配可能失效，请确保文件路径正确。")
            return

        try:
            with open(filepath, mode="r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                count = 0
                for row in reader:
                    name = row.get("行业名称", "").strip()
                    code = row.get("行业代码", "").strip()
                    parent_code = row.get("父行业名称", "").strip()
                    if not name or not code:
                        continue

                    self.sg_name_to_codes.setdefault(name, set()).add(code)
                    self.sg_code_to_entry[code] = {
                        "name": name,
                        "code": code,
                        "parent_code": parent_code,
                    }
                    count += 1
            logger.info(f"[IndustryMatcher] 成功加载国网行业字典，共 {count} 条条目。")
        except Exception as e:
            logger.error(f"[IndustryMatcher] 加载字典文件失败: {e}")

    @staticmethod
    def _split_candidates(raw_value: Optional[str]) -> List[str]:
        if raw_value is None:
            return []

        value = str(raw_value).strip()
        if not value or value in {"nan", "None", "NaN", "null", "NULL"}:
            return []

        parts = [part.strip() for part in value.split("||")]
        return [part for part in parts if part]

    def _collect_sg_hierarchy_candidates(self, names: List[str], codes: List[str]) -> List[Dict[str, str]]:
        candidates: List[Dict[str, str]] = []
        seen_pairs: Set[Tuple[str, str]] = set()

        def append_candidate(name: str, code: str) -> None:
            normalized_name = (name or "").strip()
            normalized_code = (code or "").strip()
            if not normalized_name:
                return
            key = (normalized_name, normalized_code)
            if key in seen_pairs:
                return
            seen_pairs.add(key)
            candidates.append({"name": normalized_name, "code": normalized_code})

        for name in names:
            append_candidate(name, "")

        for raw_code in codes:
            code = raw_code.strip()
            visited_codes: Set[str] = set()
            while code and code not in visited_codes:
                visited_codes.add(code)
                entry = self.sg_code_to_entry.get(code)
                if not entry:
                    break
                append_candidate(entry["name"], entry["code"])
                parent_code = entry.get("parent_code", "").strip()
                if not parent_code or parent_code == code:
                    break
                code = parent_code

        for name in names:
            for code in sorted(self.sg_name_to_codes.get(name, set())):
                entry = self.sg_code_to_entry.get(code)
                if not entry:
                    continue
                append_candidate(entry["name"], entry["code"])

        return candidates

    @staticmethod
    def _collect_tianyancha_candidates(tianyancha_industries: Optional[Dict[str, str]]) -> List[Dict[str, str]]:
        if not tianyancha_industries:
            return []

        ordered_levels = [
            ("国标行业门类", "门类"),
            ("国标行业大类", "大类"),
            ("国标行业中类", "中类"),
            ("国标行业小类", "小类"),
        ]

        candidates: List[Dict[str, str]] = []
        seen_names: Set[str] = set()
        for field_name, level_name in ordered_levels:
            raw_value = tianyancha_industries.get(field_name, "")
            value = str(raw_value).strip()
            if not value or value in {"nan", "None", "NaN", "null", "NULL"}:
                continue
            if value in seen_names:
                continue
            seen_names.add(value)
            candidates.append({"name": value, "level": level_name})
        return candidates

    def _match_layer_1(self, tianyancha_candidates: List[Dict[str, str]]) -> Optional[DiagnosisResult]:
        for candidate in tianyancha_candidates:
            matched_codes = sorted(self.sg_name_to_codes.get(candidate["name"], set()))
            if not matched_codes:
                continue
            matched_code = matched_codes[0]
            logger.info(
                "[IndustryMatcher] 命中第一层: level=%s, name=%s, code=%s",
                candidate["level"],
                candidate["name"],
                matched_code,
            )
            return DiagnosisResult(
                1.0,
                candidate["name"],
                matched_code,
                f"精确匹配：天眼查{candidate['level']}【{candidate['name']}】与国网行业字典完全一致",
            )
        return None

    def _match_layer_2(
        self,
        company_name: str,
        tianyancha_candidates: List[Dict[str, str]],
        current_sg_names: List[str],
        current_sg_codes: List[str],
    ) -> Optional[DiagnosisResult]:
        sg_candidates = self._collect_sg_hierarchy_candidates(current_sg_names, current_sg_codes)
        if not sg_candidates or not tianyancha_candidates:
            logger.info(
                "[IndustryMatcher] 第二层跳过: company=%s, sg_candidates=%d, ty_candidates=%d",
                company_name,
                len(sg_candidates),
                len(tianyancha_candidates),
            )
            return None

        level_priority = {"门类": 1, "大类": 2, "中类": 3, "小类": 4}
        best_match: Optional[Dict[str, object]] = None
        scored_candidates: List[Dict[str, object]] = []
        for sg_candidate in sg_candidates:
            sg_name = sg_candidate["name"]
            for ty_candidate in tianyancha_candidates:
                ty_name = ty_candidate["name"]
                token_score = float(fuzz.token_sort_ratio(sg_name, ty_name))
                partial_score = float(fuzz.partial_ratio(sg_name, ty_name))
                final_score = max(token_score, partial_score)
                candidate_meta = {
                    "score": final_score,
                    "token_score": token_score,
                    "partial_score": partial_score,
                    "sg_name": sg_name,
                    "sg_code": sg_candidate["code"],
                    "ty_name": ty_name,
                    "ty_level": ty_candidate["level"],
                    "level_priority": level_priority.get(ty_candidate["level"], 0),
                    "has_code": 1 if sg_candidate["code"] else 0,
                }
                scored_candidates.append(candidate_meta)

                if best_match is None:
                    best_match = candidate_meta
                    continue

                best_key = (
                    float(best_match["score"]),
                    int(best_match["level_priority"]),
                    int(best_match["has_code"]),
                    len(str(best_match["ty_name"])),
                )
                candidate_key = (
                    final_score,
                    candidate_meta["level_priority"],
                    candidate_meta["has_code"],
                    len(ty_name),
                )
                if candidate_key > best_key:
                    best_match = candidate_meta

        ranked_candidates = sorted(
            scored_candidates,
            key=lambda item: (
                float(item["score"]),
                int(item["level_priority"]),
                int(item["has_code"]),
                len(str(item["ty_name"])),
            ),
            reverse=True,
        )
        top_candidates = ranked_candidates[:3]
        top_summary = "; ".join(
            (
                f"国网[{item['sg_name']}/{item['sg_code'] or '-'}] vs "
                f"天眼查{item['ty_level']}[{item['ty_name']}] "
                f"score={float(item['score']):.1f}"
                f"(token={float(item['token_score']):.1f},partial={float(item['partial_score']):.1f})"
            )
            for item in top_candidates
        )

        if not best_match or float(best_match["score"]) < self.fuzzy_threshold:
            logger.info(
                "[IndustryMatcher] 第二层未命中: company=%s, threshold=%.1f, sg_candidates=%d, ty_candidates=%d, top=%s",
                company_name,
                self.fuzzy_threshold,
                len(sg_candidates),
                len(tianyancha_candidates),
                top_summary or "无候选",
            )
            return None

        logger.info(
            "[IndustryMatcher] 命中第二层: company=%s, threshold=%.1f, sg_candidates=%d, ty_candidates=%d, "
            "winner=国网[%s/%s] vs 天眼查%s[%s], score=%.1f(token=%.1f, partial=%.1f), top=%s",
            company_name,
            self.fuzzy_threshold,
            len(sg_candidates),
            len(tianyancha_candidates),
            best_match["sg_name"],
            best_match["sg_code"] or "-",
            best_match["ty_level"],
            best_match["ty_name"],
            float(best_match["score"]),
            float(best_match["token_score"]),
            float(best_match["partial_score"]),
            top_summary,
        )
        return DiagnosisResult(
            round(float(best_match["score"]) / 100.0, 4),
            str(best_match["sg_name"]),
            str(best_match["sg_code"]),
            "相似度匹配："
            f"国网多层级候选【{best_match['sg_name']}】与天眼查{best_match['ty_level']}【{best_match['ty_name']}】"
            f"命中最高分 {float(best_match['score']):.1f} "
            f"(token_sort={float(best_match['token_score']):.1f}, partial={float(best_match['partial_score']):.1f})",
        )

    def match(
        self,
        company_name: str,
        tianyancha_industries: Optional[Dict[str, str]],
        business_scope: str,
        current_sg_name: str = "",
        current_sg_code: str = "",
    ) -> DiagnosisResult:
        logger.info("[IndustryMatcher] 开始诊断企业: %s", company_name)

        current_sg_names = self._split_candidates(current_sg_name)
        current_sg_codes = self._split_candidates(current_sg_code)
        tianyancha_candidates = self._collect_tianyancha_candidates(tianyancha_industries)
        logger.info(
            "[IndustryMatcher] 输入摘要: company=%s, sg_names=%s, sg_codes=%s, ty_candidates=%s, has_business_scope=%s",
            company_name,
            current_sg_names,
            current_sg_codes,
            [f"{item['level']}:{item['name']}" for item in tianyancha_candidates],
            bool((business_scope or "").strip()),
        )

        result_layer_1 = self._match_layer_1(tianyancha_candidates)
        if result_layer_1:
            return result_layer_1

        result_layer_2 = self._match_layer_2(
            company_name,
            tianyancha_candidates,
            current_sg_names,
            current_sg_codes,
        )
        if result_layer_2:
            return result_layer_2

        logger.info(
            "[IndustryMatcher] [%s] 触发第三层匹配 (LLM Agent 诊断): second_layer_threshold=%.1f",
            company_name,
            self.fuzzy_threshold,
        )
        return self.agent.diagnose(
            company_name,
            business_scope,
            current_sg_names[0] if current_sg_names else "",
        )
