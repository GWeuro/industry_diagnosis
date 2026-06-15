# src/industry_matcher.py
import csv
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from openpyxl import load_workbook
from rapidfuzz import fuzz

from config.database import FUZZY_THRESHOLD
from src.agent_llm import AgentFactory, DiagnosisResult
from utils.logger import setup_logger
from utils.text import clean_value, split_candidates, normalize_name

logger = setup_logger("industry_matcher")


class IndustryMatcher:
    """国网行业标签核心匹配器，按 9 大业务场景产出明确诊断状态。"""

    VALID_STATUSES = {"正确", "疑似错误", "无法匹配", "需人工复核"}
    VIRTUAL_NODE_CODES = {"99AA", "AAAA"}
    FALLBACK_TERMS = ("其他未列明", "未列明", "其他", "杂项")

    def __init__(self, data_dir: str = "data", fuzzy_threshold: Optional[float] = None):
        self.sg_code_to_nodes: Dict[str, List[Dict[str, object]]] = {}
        self.sg_name_to_nodes: Dict[str, List[Dict[str, object]]] = {}
        self.sg_leaf_codes: Set[str] = set()
        self.sg_leaf_names: Set[str] = set()
        self.gb_small_name_to_code: Dict[str, str] = {}
        self.agent = AgentFactory.create_agent()
        self.fuzzy_threshold = float(
            FUZZY_THRESHOLD if fuzzy_threshold is None else fuzzy_threshold
        )
        self._load_dictionaries(data_dir)
        logger.info(
            "[IndustryMatcher] 初始化完成: data_dir=%s, sg_codes=%d, gb_small=%d, fuzzy_threshold=%.1f",
            data_dir,
            len(self.sg_code_to_nodes),
            len(self.gb_small_name_to_code),
            self.fuzzy_threshold,
        )

    def _load_dictionaries(self, data_dir: str) -> None:
        sg_path = self._find_data_file(data_dir, "全行业.xlsx")
        gb_path = self._find_data_file(data_dir, "国民经济行业分类表.csv")

        if sg_path:
            self._load_state_grid_dictionary(sg_path)
        else:
            logger.warning("[IndustryMatcher] 未找到全行业.xlsx，国网末级判断将不可用。")

        if gb_path:
            self._load_gb_dictionary(gb_path)
        else:
            logger.warning("[IndustryMatcher] 未找到国民经济行业分类表.csv，国标小类代码补齐将不可用。")

    @staticmethod
    def _find_data_file(data_dir: str, filename: str) -> Optional[Path]:
        candidates = [
            Path(data_dir) / filename,
            Path.cwd() / data_dir / filename,
            Path.cwd() / ".." / ".." / "00_raw" / filename,
            Path(__file__).resolve().parents[3] / "00_raw" / filename,
        ]
        for path in candidates:
            resolved = path.resolve()
            if resolved.exists():
                return resolved
        return None

    @staticmethod
    def _clean(value: object) -> str:
        return clean_value(value)

    @classmethod
    def _normalize_name(cls, value: object) -> str:
        return normalize_name(value)

    @staticmethod
    def _split_candidates(raw_value: Optional[str]) -> List[str]:
        return split_candidates(raw_value)

    def _load_state_grid_dictionary(self, filepath: Path) -> None:
        wb = load_workbook(filepath, data_only=True)
        ws = wb.active
        loaded_rows = 0

        for row_idx in range(2, ws.max_row + 1):
            row_nodes: List[Dict[str, object]] = []
            for level, code_col, name_col in [
                (1, 1, 2),
                (2, 3, 4),
                (3, 5, 6),
                (4, 7, 8),
                (5, 9, 10),
            ]:
                code = self._clean(ws.cell(row_idx, code_col).value)
                name = self._clean(ws.cell(row_idx, name_col).value)
                if not code and not name:
                    continue
                row_nodes.append(
                    {
                        "row": row_idx,
                        "level": level,
                        "code": code,
                        "name": name,
                        "norm_name": self._normalize_name(name),
                    }
                )

            if not row_nodes:
                continue

            leaf = next((node for node in row_nodes if node["name"]), row_nodes[0])
            loaded_rows += 1
            for index, node in enumerate(row_nodes):
                node["is_leaf"] = node is leaf
                node["chain"] = row_nodes
                node["ancestors"] = row_nodes[index + 1 :]
                code = str(node["code"])
                norm_name = str(node["norm_name"])
                if code:
                    self.sg_code_to_nodes.setdefault(code, []).append(node)
                if norm_name:
                    self.sg_name_to_nodes.setdefault(norm_name, []).append(node)
                if node["is_leaf"]:
                    if code:
                        self.sg_leaf_codes.add(code)
                    if norm_name:
                        self.sg_leaf_names.add(norm_name)

        logger.info("[IndustryMatcher] 成功加载国网全行业字典: %s, 行数=%d", filepath, loaded_rows)

    def _load_gb_dictionary(self, filepath: Path) -> None:
        with filepath.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                small_name = self._normalize_name(row.get("类别名称"))
                small_code = self._clean(row.get("小类"))
                if small_name and small_code:
                    self.gb_small_name_to_code[small_name] = small_code
        logger.info("[IndustryMatcher] 成功加载国标小类字典: %s, 小类=%d", filepath, len(self.gb_small_name_to_code))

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
            value = IndustryMatcher._clean(tianyancha_industries.get(field_name, ""))
            norm_name = IndustryMatcher._normalize_name(value)
            if not value or norm_name in seen_names:
                continue
            seen_names.add(norm_name)
            candidates.append({"name": value, "norm_name": norm_name, "level": level_name})
        return candidates

    def _resolve_current_nodes(self, names: List[str], codes: List[str]) -> List[Dict[str, object]]:
        resolved: List[Dict[str, object]] = []
        seen: Set[Tuple[str, str, int]] = set()
        norm_names = {self._normalize_name(name) for name in names if self._normalize_name(name)}

        def append_node(node: Dict[str, object]) -> None:
            key = (str(node.get("code", "")), str(node.get("norm_name", "")), int(node.get("level", 0)))
            if key in seen:
                return
            seen.add(key)
            resolved.append(node)

        for code in codes:
            for node in self.sg_code_to_nodes.get(code, []):
                if norm_names and str(node.get("norm_name", "")) not in norm_names:
                    continue
                append_node(node)

        if resolved:
            return resolved

        for name in names:
            for node in self.sg_name_to_nodes.get(self._normalize_name(name), []):
                append_node(node)

        return resolved

    def _has_fallback_term(self, name: str) -> bool:
        norm_name = self._normalize_name(name)
        return any(term in norm_name for term in self.FALLBACK_TERMS)

    def _iter_leaf_nodes(self) -> List[Dict[str, object]]:
        leaves: List[Dict[str, object]] = []
        seen: Set[Tuple[str, str, int]] = set()
        for nodes in self.sg_code_to_nodes.values():
            for node in nodes:
                if not bool(node.get("is_leaf")):
                    continue
                key = (
                    str(node.get("code", "")),
                    str(node.get("norm_name", "")),
                    int(node.get("level", 0)),
                )
                if key in seen:
                    continue
                seen.add(key)
                leaves.append(node)
        return leaves

    def _leaf_candidate_summary(
        self,
        leaf: Dict[str, object],
        gb_candidate: Dict[str, str],
        matched_node: Dict[str, object],
        match_type: str,
        score: float,
    ) -> Dict[str, object]:
        chain = list(leaf.get("chain", []))
        path = [
            str(node.get("name", ""))
            for node in reversed(chain)
            if self._clean(node.get("name", ""))
        ]
        return {
            "code": str(leaf.get("code", "")),
            "name": str(leaf.get("name", "")),
            "path": " > ".join(path),
            "matched_gb_level": gb_candidate["level"],
            "matched_gb_name": gb_candidate["name"],
            "matched_state_grid_name": str(matched_node.get("name", "")),
            "match_type": match_type,
            "score": round(score, 1),
        }

    def _state_grid_leaf_suggestions(
        self,
        candidates: List[Dict[str, str]],
        limit: int = 30,
    ) -> List[Dict[str, object]]:
        if not candidates:
            return []

        level_priority = {"门类": 1, "大类": 2, "中类": 3, "小类": 4}
        ordered_candidates = sorted(
            candidates,
            key=lambda item: level_priority.get(item["level"], 0),
            reverse=True,
        )
        leaves = self._iter_leaf_nodes()

        def dedupe(items: List[Dict[str, object]]) -> List[Dict[str, object]]:
            unique: List[Dict[str, object]] = []
            seen_codes: Set[str] = set()
            for item in sorted(
                items,
                key=lambda value: (
                    float(value["score"]),
                    level_priority.get(str(value["matched_gb_level"]), 0),
                    len(str(value["name"])),
                ),
                reverse=True,
            ):
                code = str(item.get("code", ""))
                if code in seen_codes:
                    continue
                seen_codes.add(code)
                unique.append(item)
                if len(unique) >= limit:
                    break
            return unique

        for gb_candidate in ordered_candidates:
            exact_matches: List[Dict[str, object]] = []
            for leaf in leaves:
                for chain_node in leaf.get("chain", []):
                    if str(chain_node.get("norm_name", "")) == gb_candidate["norm_name"]:
                        exact_matches.append(
                            self._leaf_candidate_summary(leaf, gb_candidate, chain_node, "exact", 100.0)
                        )
                        break
            if exact_matches:
                return dedupe(exact_matches)

        fuzzy_matches: List[Dict[str, object]] = []
        for gb_candidate in ordered_candidates:
            for leaf in leaves:
                best_node: Optional[Dict[str, object]] = None
                best_score = 0.0
                for chain_node in leaf.get("chain", []):
                    score = max(
                        float(fuzz.token_sort_ratio(str(chain_node.get("name", "")), gb_candidate["name"])),
                        float(fuzz.partial_ratio(str(chain_node.get("name", "")), gb_candidate["name"])),
                    )
                    if score > best_score:
                        best_score = score
                        best_node = chain_node
                if best_node and best_score >= self.fuzzy_threshold:
                    fuzzy_matches.append(
                        self._leaf_candidate_summary(leaf, gb_candidate, best_node, "fuzzy", best_score)
                    )
        return dedupe(fuzzy_matches)

    def _find_leaf_by_suggestion(self, name: str, code: str) -> Optional[Dict[str, object]]:
        clean_name = self._clean(name)
        clean_code = self._clean(code)
        if clean_code:
            for node in self.sg_code_to_nodes.get(clean_code, []):
                if bool(node.get("is_leaf")):
                    return node
        if clean_name:
            for node in self.sg_name_to_nodes.get(self._normalize_name(clean_name), []):
                if bool(node.get("is_leaf")):
                    return node
        return None

    def _normalize_llm_suggestion(self, result: DiagnosisResult) -> None:
        leaf = self._find_leaf_by_suggestion(
            result.suggested_industry_name,
            result.suggested_industry_code,
        )
        if leaf:
            result.suggested_industry_name = str(leaf.get("name", ""))
            result.suggested_industry_code = str(leaf.get("code", ""))
            return

        if result.suggested_industry_name or result.suggested_industry_code:
            result.diagnosis_explanation = (
                f"{result.diagnosis_explanation}；LLM返回的建议行业不在国网末级行业字典中，"
                "已清空建议行业，需人工复核"
            )
            result.suggested_industry_name = ""
            result.suggested_industry_code = ""
        if result.diagnosis_status == "疑似错误":
            result.diagnosis_status = "需人工复核"

    @staticmethod
    def _normalize_scenario(value: object, fallback: str) -> str:
        compact = re.sub(r"\s+", "", str(value or "").strip())
        if re.fullmatch(r"场景[1-9]", compact):
            return compact
        return fallback

    @staticmethod
    def _node_summary(node: Optional[Dict[str, object]]) -> Dict[str, object]:
        if not node:
            return {}
        return {
            "code": str(node.get("code", "")),
            "name": str(node.get("name", "")),
            "level": int(node.get("level", 0)),
            "is_leaf": bool(node.get("is_leaf")),
            "ancestors": [
                {
                    "code": str(ancestor.get("code", "")),
                    "name": str(ancestor.get("name", "")),
                    "level": int(ancestor.get("level", 0)),
                }
                for ancestor in node.get("ancestors", [])
            ],
        }

    @staticmethod
    def _result(
        confidence: float,
        name: str,
        code: str,
        explanation: str,
        status: str,
        scenario: str,
    ) -> DiagnosisResult:
        return DiagnosisResult(confidence, name, code, explanation, status, scenario)

    def _call_llm(
        self,
        company_name: str,
        business_scope: str,
        current_node: Optional[Dict[str, object]],
        tianyancha_candidates: List[Dict[str, str]],
        expected_status: str,
        scenario: str,
        reason: str,
    ) -> DiagnosisResult:
        current_name = str(current_node.get("name", "")) if current_node else ""
        leaf_suggestions = self._state_grid_leaf_suggestions(tianyancha_candidates)
        context = {
            "expected_status": expected_status,
            "scenario": scenario,
            "reason": reason,
            "state_grid_current": self._node_summary(current_node),
            "tianyancha_gb_candidates": tianyancha_candidates,
            "state_grid_leaf_candidates": leaf_suggestions,
            "recommendation_requirement": "suggested_industry_name/suggested_industry_code 必须是国网最末级行业；优先从 state_grid_leaf_candidates 中选择。不能返回国标小类名称或国标代码。",
        }
        logger.info(
            "[IndustryMatcher] 触发 LLM: company=%s, scenario=%s, expected_status=%s, reason=%s",
            company_name,
            scenario,
            expected_status,
            reason,
        )
        result = self.agent.diagnose(company_name, business_scope, current_name, context)
        if not result.diagnosis_status:
            result.diagnosis_status = expected_status
        if result.diagnosis_status not in self.VALID_STATUSES:
            result.diagnosis_status = expected_status
        result.diagnosis_scenario = self._normalize_scenario(result.diagnosis_scenario, scenario)
        self._normalize_llm_suggestion(result)
        if result.diagnosis_status == "疑似错误" and not result.suggested_industry_name and not result.suggested_industry_code:
            result.diagnosis_status = "需人工复核"
            result.diagnosis_explanation = (
                f"{result.diagnosis_explanation}；未形成有效国网建议行业，需人工复核"
            )
        if scenario == "场景4" and result.diagnosis_status == "正确":
            result.diagnosis_status = "疑似错误"
            result.diagnosis_explanation = (
                f"{result.diagnosis_explanation}；原国网行业未匹配到最末级，按场景4精度不足口径归为疑似错误"
            )
        return result

    def _exact_match_gb(self, names: List[str], tianyancha_candidates: List[Dict[str, str]]) -> Optional[Dict[str, str]]:
        norm_names = {self._normalize_name(name) for name in names if self._normalize_name(name)}
        for candidate in reversed(tianyancha_candidates):
            if candidate["norm_name"] in norm_names:
                return candidate
        return None

    def _fuzzy_match_gb(self, name: str, tianyancha_candidates: List[Dict[str, str]]) -> Optional[Dict[str, object]]:
        if not name or not tianyancha_candidates:
            return None
        best_match: Optional[Dict[str, object]] = None
        level_priority = {"门类": 1, "大类": 2, "中类": 3, "小类": 4}
        for candidate in tianyancha_candidates:
            token_score = float(fuzz.token_sort_ratio(name, candidate["name"]))
            partial_score = float(fuzz.partial_ratio(name, candidate["name"]))
            score = max(token_score, partial_score)
            item = {
                "score": score,
                "token_score": token_score,
                "partial_score": partial_score,
                "name": candidate["name"],
                "level": candidate["level"],
                "level_priority": level_priority.get(candidate["level"], 0),
            }
            if best_match is None or (
                score,
                int(item["level_priority"]),
                len(str(candidate["name"])),
            ) > (
                float(best_match["score"]),
                int(best_match["level_priority"]),
                len(str(best_match["name"])),
            ):
                best_match = item
        if best_match and float(best_match["score"]) >= self.fuzzy_threshold:
            return best_match
        return None

    def match(
        self,
        company_name: str,
        tianyancha_industries: Optional[Dict[str, str]],
        business_scope: str,
        current_sg_name: str = "",
        current_sg_code: str = "",
    ) -> DiagnosisResult:
        logger.info("[IndustryMatcher] 开始诊断企业: %s", company_name)

        company = self._clean(company_name)
        scope = self._clean(business_scope)
        current_sg_names = self._split_candidates(current_sg_name)
        current_sg_codes = self._split_candidates(current_sg_code)
        tianyancha_candidates = self._collect_tianyancha_candidates(tianyancha_industries)
        logger.info(
            "[IndustryMatcher] 输入摘要: company=%s, sg_names=%s, sg_codes=%s, ty_candidates=%s, has_business_scope=%s",
            company,
            current_sg_names,
            current_sg_codes,
            [f"{item['level']}:{item['name']}" for item in tianyancha_candidates],
            bool(scope),
        )

        if not company or (not current_sg_names and not current_sg_codes):
            return self._result(
                -1.0,
                "需人工复核",
                "",
                "基础比对数据严重缺失，无法执行自动化诊断",
                "需人工复核",
                "场景9",
            )

        if any(code in self.VIRTUAL_NODE_CODES for code in current_sg_codes):
            return self._result(
                0.0,
                "",
                "",
                "命中国网虚拟节点黑名单，内部纯统计节点无实体国标映射意义",
                "无法匹配",
                "场景8",
            )

        if not tianyancha_candidates and not scope:
            return self._result(
                -1.0,
                "需人工复核",
                "",
                "天眼查国标行业与经营范围均缺失，无法执行自动化诊断",
                "需人工复核",
                "场景9",
            )

        current_nodes = self._resolve_current_nodes(current_sg_names, current_sg_codes)
        if not current_nodes:
            return self._call_llm(
                company,
                scope,
                None,
                tianyancha_candidates,
                "需人工复核",
                "场景9",
                "国网行业无法在全行业字典中定位",
            )

        current_node = current_nodes[0]
        current_name = str(current_node.get("name", ""))
        current_code = str(current_node.get("code", ""))
        is_leaf = bool(current_node.get("is_leaf"))

        if not is_leaf:
            return self._call_llm(
                company,
                scope,
                current_node,
                tianyancha_candidates,
                "疑似错误",
                "场景4",
                "国网当前行业不是最末级，触发精度升级",
            )

        if self._has_fallback_term(current_name):
            return self._call_llm(
                company,
                scope,
                current_node,
                tianyancha_candidates,
                "疑似错误",
                "场景6",
                "国网当前行业为兜底词汇，禁止仅凭字面相似度直接通过",
            )

        exact_leaf_match = self._exact_match_gb([current_name], tianyancha_candidates)
        if exact_leaf_match:
            return self._result(
                1.0,
                current_name,
                current_code,
                f"子类实现精准匹配：国网最末级行业【{current_name}】与国标{exact_leaf_match['level']}【{exact_leaf_match['name']}】相符，保留营销档案中原行业",
                "正确",
                "场景1",
            )

        fuzzy_leaf_match = self._fuzzy_match_gb(current_name, tianyancha_candidates)
        if fuzzy_leaf_match:
            return self._result(
                round(float(fuzzy_leaf_match["score"]) / 100.0, 4),
                current_name,
                current_code,
                f"现场高精行业与国标{fuzzy_leaf_match['level']}【{fuzzy_leaf_match['name']}】高相似，score={float(fuzzy_leaf_match['score']):.1f}，保留国网侧高精度分类",
                "正确",
                "场景5",
            )

        ancestor_names = [str(node.get("name", "")) for node in current_node.get("ancestors", [])]
        exact_parent_match = self._exact_match_gb(ancestor_names, tianyancha_candidates)
        if exact_parent_match:
            return self._call_llm(
                company,
                scope,
                current_node,
                tianyancha_candidates,
                "疑似错误",
                "场景2",
                f"国网上级行业【{exact_parent_match['name']}】与国标{exact_parent_match['level']}相符，但最末级行业存在偏差",
            )

        best_parent_match = None
        for ancestor_name in ancestor_names:
            match = self._fuzzy_match_gb(ancestor_name, tianyancha_candidates)
            if not match:
                continue
            if best_parent_match is None or float(match["score"]) > float(best_parent_match["score"]):
                best_parent_match = match
        if best_parent_match:
            return self._call_llm(
                company,
                scope,
                current_node,
                tianyancha_candidates,
                "疑似错误",
                "场景2",
                f"国网上级行业与国标{best_parent_match['level']}高相似，但最末级行业存在偏差",
            )

        if tianyancha_candidates:
            return self._call_llm(
                company,
                scope,
                current_node,
                tianyancha_candidates,
                "无法匹配",
                "场景3",
                "国网最末级及其上级链均未命中国标任一级，原标签与国标体系完全错位",
            )

        return self._call_llm(
            company,
            scope,
            current_node,
            tianyancha_candidates,
            "正确",
            "场景7",
            "缺少国标结构化行业，仅能由大模型依据经营范围判断跨体系语义等价",
        )
