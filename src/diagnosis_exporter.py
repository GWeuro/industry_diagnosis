"""行业标签诊断报告导出模块"""
from datetime import datetime
from pathlib import Path
import re
from typing import Dict, Iterable, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config.database import FUZZY_THRESHOLD, REPORT_DIR
from utils.logger import setup_logger
from utils.text import clean_value, split_candidates

logger = setup_logger("diagnosis_exporter")


class DiagnosisExporter:
    """生成行业标签 Excel 诊断报告。"""

    DETAIL_COLUMNS = [
        "企业名称",
        "当前行业名称",
        "当前行业代码",
        "国标门类",
        "国标大类",
        "国标中类",
        "国标小类",
        "匹配置信度",
        "建议行业名称",
        "建议行业代码",
        "诊断说明",
        "诊断场景",
        "诊断状态",
    ]

    STATUS_ORDER = {
        "疑似错误": 0,
        "需人工复核": 1,
        "无法匹配": 2,
        "正确": 3,
    }

    def __init__(self, output_dir: Optional[str] = None, confidence_threshold: Optional[float] = None):
        configured_dir = REPORT_DIR if output_dir is None else output_dir
        if configured_dir == "reports":
            configured_dir = "data/reports"
        self.output_dir = Path(configured_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.confidence_threshold = (
            float(FUZZY_THRESHOLD) / 100.0
            if confidence_threshold is None
            else float(confidence_threshold)
        )

    def export_from_db(
        self,
        db,
        table_company: str = "company_info",
        table_commercial: str = "commercial_users",
    ) -> str:
        """从数据库读取诊断结果并生成报告。"""
        rows = self._fetch_rows(db, table_company, table_commercial)
        return self.export(rows)

    def export(self, rows: Iterable[Dict[str, object]]) -> str:
        """根据已查询出的诊断记录生成 Excel 文件。"""
        prepared_rows = [self._prepare_row(row) for row in rows]
        prepared_rows.sort(
            key=lambda item: (
                self.STATUS_ORDER.get(item["诊断状态"], 99),
                str(item["企业名称"] or ""),
            )
        )

        workbook = Workbook()
        summary_sheet = workbook.active
        summary_sheet.title = "诊断汇总"
        detail_sheet = workbook.create_sheet("疑似错误明细")
        all_sheet = workbook.create_sheet("全量诊断结果")

        self._write_summary_sheet(summary_sheet, prepared_rows)
        suspected_rows = [row for row in prepared_rows if row["诊断状态"] == "疑似错误"]
        self._write_detail_sheet(detail_sheet, suspected_rows)
        self._write_detail_sheet(all_sheet, prepared_rows)

        filename = f"行业标签诊断报告_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        filepath = self.output_dir / filename
        workbook.save(filepath)
        logger.info("✓ Excel 诊断报告已生成: %s", filepath)
        return str(filepath)

    def _fetch_rows(self, db, table_company: str, table_commercial: str) -> List[Dict[str, object]]:
        query = f"""
            WITH eligible_user AS (
                SELECT DISTINCT
                    "用户名"
                FROM {table_commercial}
                WHERE is_active = TRUE
                  AND (
                    UPPER(REGEXP_REPLACE(TRIM(COALESCE("统一社会信用代码_营业执照编码", '')), '[^0-9A-Z]', '', 'g'))
                          ~ '^9[0-9A-HJ-NPQRTUWXY]{{17}}$'
                     OR UPPER(REGEXP_REPLACE(TRIM(COALESCE("统一社会信用代码_营业执照编码", '')), '[^0-9A-Z]', '', 'g'))
                          ~ '^[0-9]{{15}}$'
                  )
            )
            SELECT
                COALESCE(ci."原文件导入名称", ci."系统匹配企业名称") AS "企业名称",
                ci."系统匹配企业名称",
                ci."原文件导入名称",
                ci."国标行业门类",
                ci."国标行业大类",
                ci."国标行业中类",
                ci."国标行业小类",
                ci."suggested_industry_name",
                ci."suggested_industry_code",
                ci."match_confidence",
                ci."diagnosis_explanation",
                ci."diagnosis_status",
                ci."diagnosis_scenario",
                cu."当前行业名称",
                cu."当前行业代码"
            FROM {table_company} ci
            JOIN eligible_user eu ON eu."用户名" = ci."原文件导入名称"
            LEFT JOIN (
                SELECT
                    "用户名",
                    STRING_AGG(DISTINCT TRIM("行业名称"), '||')
                        FILTER (WHERE "行业名称" IS NOT NULL AND TRIM("行业名称") <> '') AS "当前行业名称",
                    STRING_AGG(DISTINCT TRIM("行业代码"), '||')
                        FILTER (WHERE "行业代码" IS NOT NULL AND TRIM("行业代码") <> '') AS "当前行业代码"
                FROM {table_commercial}
                WHERE is_active = TRUE
                GROUP BY "用户名"
            ) cu
                ON cu."用户名" = ci."原文件导入名称"
            WHERE COALESCE(ci."原文件导入名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
              AND COALESCE(ci."系统匹配企业名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
              AND COALESCE(ci."企业(机构)类型", '') !~ '(村级集体|村民委员会|居民委员会|基层工会|宗教活动场所|事业单位|机关|社会组织|编办|民办非企业)'
            ORDER BY ci.id ASC
        """
        try:
            return db.execute_query(query, fetch="all")
        except Exception as e:
            logger.error("读取诊断报告数据失败: %s", e)
            raise

    def _prepare_row(self, row: Dict[str, object]) -> Dict[str, object]:
        company_name = self._clean(row.get("企业名称")) or self._clean(row.get("系统匹配企业名称"))
        current_name = self._clean(row.get("当前行业名称"))
        current_code = self._clean(row.get("当前行业代码"))
        suggested_name = self._clean(row.get("suggested_industry_name"))
        suggested_code = self._clean(row.get("suggested_industry_code"))
        explanation = self._clean(row.get("diagnosis_explanation"))
        confidence = self._to_float(row.get("match_confidence"))
        explicit_status = self._clean(row.get("diagnosis_status"))
        status = (
            explicit_status
            if explicit_status in self.STATUS_ORDER
            else self._classify_status(current_name, current_code, suggested_name, suggested_code, confidence)
        )

        return {
            "企业名称": company_name,
            "当前行业名称": current_name,
            "当前行业代码": current_code,
            "国标门类": self._clean(row.get("国标行业门类")),
            "国标大类": self._clean(row.get("国标行业大类")),
            "国标中类": self._clean(row.get("国标行业中类")),
            "国标小类": self._clean(row.get("国标行业小类")),
            "匹配置信度": confidence,
            "建议行业名称": suggested_name,
            "建议行业代码": suggested_code,
            "诊断说明": explanation,
            "诊断场景": self._normalize_scenario(row.get("diagnosis_scenario")),
            "诊断状态": status,
        }

    @staticmethod
    def _normalize_scenario(value: object) -> str:
        compact = re.sub(r"\s+", "", str(value or "").strip())
        if re.fullmatch(r"场景[1-9]", compact):
            return compact
        if compact == "场景":
            return "场景2"
        return compact

    def _classify_status(
        self,
        current_name: str,
        current_code: str,
        suggested_name: str,
        suggested_code: str,
        confidence: Optional[float],
    ) -> str:
        if not suggested_name and not suggested_code:
            return "无法匹配"
        if suggested_name == "需人工复核" or confidence is None or confidence < 0:
            return "需人工复核"
        if not current_name and not current_code:
            return "无法匹配"
        if confidence < self.confidence_threshold:
            return "需人工复核"

        current_names = self._split_candidates(current_name)
        current_codes = self._split_candidates(current_code)
        if suggested_name and suggested_name in current_names:
            return "正确"
        if suggested_code and suggested_code in current_codes:
            return "正确"
        return "疑似错误"

    def _write_summary_sheet(self, sheet, rows: List[Dict[str, object]]) -> None:
        total = len(rows)
        counts = {
            "正确": 0,
            "疑似错误": 0,
            "无法匹配": 0,
            "需人工复核": 0,
        }
        for row in rows:
            counts[row["诊断状态"]] = counts.get(row["诊断状态"], 0) + 1

        sheet.append(["指标", "数量", "占比"])
        summary_items = [
            ("总诊断企业数", total),
            ("正确数量及占比", counts["正确"]),
            ("疑似错误数量及占比", counts["疑似错误"]),
            ("无法匹配数量及占比", counts["无法匹配"]),
            ("需人工复核数量及占比", counts["需人工复核"]),
        ]
        for label, count in summary_items:
            ratio = "" if label == "总诊断企业数" else self._format_ratio(count, total)
            sheet.append([label, count, ratio])

        self._style_header(sheet, 1, 3)
        self._auto_fit_columns(sheet)

    def _write_detail_sheet(self, sheet, rows: List[Dict[str, object]]) -> None:
        sheet.append(self.DETAIL_COLUMNS)
        for row in rows:
            sheet.append([row.get(column, "") for column in self.DETAIL_COLUMNS])

        self._style_header(sheet, 1, len(self.DETAIL_COLUMNS))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        self._highlight_suspected_rows(sheet)
        self._auto_fit_columns(sheet)

    @staticmethod
    def _style_header(sheet, row_num: int, column_count: int) -> None:
        fill = PatternFill("solid", fgColor="1F4E78")
        font = Font(color="FFFFFF", bold=True)
        for cell in sheet[row_num][:column_count]:
            cell.fill = fill
            cell.font = font
            cell.alignment = Alignment(horizontal="center", vertical="center")

    @staticmethod
    def _highlight_suspected_rows(sheet) -> None:
        fill = PatternFill("solid", fgColor="FCE4D6")
        status_column = None
        for idx, cell in enumerate(sheet[1], start=1):
            if cell.value == "诊断状态":
                status_column = idx
                break
        if status_column is None:
            return

        for row in sheet.iter_rows(min_row=2):
            if row[status_column - 1].value == "疑似错误":
                for cell in row:
                    cell.fill = fill

    @staticmethod
    def _auto_fit_columns(sheet) -> None:
        for column_cells in sheet.columns:
            max_length = 0
            column_letter = get_column_letter(column_cells[0].column)
            for cell in column_cells:
                value = "" if cell.value is None else str(cell.value)
                max_length = max(max_length, len(value))
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            sheet.column_dimensions[column_letter].width = min(max(max_length + 2, 10), 36)

    @staticmethod
    def _format_ratio(count: int, total: int) -> str:
        if total <= 0:
            return "0.00%"
        return f"{count / total:.2%}"

    @staticmethod
    def _split_candidates(value: str) -> List[str]:
        return split_candidates(str(value or ""))

    @staticmethod
    def _clean(value: object) -> str:
        return clean_value(value)

    @staticmethod
    def _to_float(value: object) -> Optional[float]:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
