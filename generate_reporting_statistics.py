#!/usr/bin/env python3
"""Generate management-reporting statistics from the diagnosis database."""
from __future__ import annotations

import argparse
import csv
import os
import re
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET


APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from src import reporting_statistics  # noqa: E402


ELIGIBLE_COMPANY_CTE = r"""
WITH eligible_user AS (
  SELECT DISTINCT
    "用户名",
    UPPER(REGEXP_REPLACE(TRIM(COALESCE("统一社会信用代码_营业执照编码", '')), '[^0-9A-Z]', '', 'g')) AS clean_certificate_code
  FROM commercial_users
  WHERE is_active = TRUE
    AND (
      UPPER(REGEXP_REPLACE(TRIM(COALESCE("统一社会信用代码_营业执照编码", '')), '[^0-9A-Z]', '', 'g'))
        ~ '^9[0-9A-HJ-NPQRTUWXY]{17}$'
      OR UPPER(REGEXP_REPLACE(TRIM(COALESCE("统一社会信用代码_营业执照编码", '')), '[^0-9A-Z]', '', 'g'))
        ~ '^[0-9]{15}$'
    )
),
eligible_company AS (
  SELECT
    ci.*,
    eu.clean_certificate_code AS source_certificate_code
  FROM company_info ci
  JOIN eligible_user eu ON eu."用户名" = ci."原文件导入名称"
  WHERE COALESCE(ci."原文件导入名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
    AND COALESCE(ci."系统匹配企业名称", '') !~ '(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)'
    AND COALESCE(ci."企业(机构)类型", '') !~ '(村级集体|村民委员会|居民委员会|基层工会|宗教活动场所|事业单位|机关|社会组织|编办|民办非企业)'
)
"""


CATEGORY_SQL = ELIGIBLE_COMPANY_CTE + r"""
SELECT
  "国标行业门类",
  diagnosis_status,
  suggested_industry_name,
  suggested_industry_code
FROM eligible_company
ORDER BY id;
"""

CITY_SQL = ELIGIBLE_COMPANY_CTE + r""",
city AS (
  SELECT
    "用户名",
    MIN(NULLIF(TRIM("地市"), '')) AS "地市"
  FROM commercial_users
  WHERE is_active = TRUE
  GROUP BY "用户名"
)
SELECT
  COALESCE(city."地市", '未匹配地市') AS "地市",
  COALESCE(NULLIF(TRIM(ci.diagnosis_status), ''), '未提供') AS diagnosis_status,
  ci.suggested_industry_name,
  ci.suggested_industry_code
FROM eligible_company ci
LEFT JOIN city ON city."用户名" = ci."原文件导入名称"
ORDER BY ci.id;
"""

SUSPECTED_SQL = ELIGIBLE_COMPANY_CTE + r""",
current_industry AS (
  SELECT
    "用户名",
    STRING_AGG(DISTINCT TRIM("行业名称"), '||')
      FILTER (WHERE "行业名称" IS NOT NULL AND TRIM("行业名称") <> '') AS "当前行业名称",
    STRING_AGG(DISTINCT TRIM("行业代码"), '||')
      FILTER (WHERE "行业代码" IS NOT NULL AND TRIM("行业代码") <> '') AS "当前行业代码"
  FROM commercial_users
  WHERE is_active = TRUE
  GROUP BY "用户名"
)
SELECT
  COALESCE(ci."原文件导入名称", ci."系统匹配企业名称") AS "企业名称",
  current_industry."当前行业名称",
  current_industry."当前行业代码",
  ci.suggested_industry_name AS "建议行业名称",
  ci.suggested_industry_code AS "建议行业代码",
  ci.diagnosis_status AS "诊断状态",
  ci.diagnosis_scenario AS "诊断场景"
FROM eligible_company ci
LEFT JOIN current_industry ON current_industry."用户名" = ci."原文件导入名称"
WHERE ci.diagnosis_status = '疑似错误'
  AND NULLIF(TRIM(COALESCE(ci.suggested_industry_name, '')), '') IS NOT NULL
  AND TRIM(COALESCE(ci.suggested_industry_name, '')) <> '需人工复核'
  AND NULLIF(TRIM(COALESCE(ci.suggested_industry_code, '')), '') IS NOT NULL
ORDER BY ci.id;
"""

SCENE_SQL = ELIGIBLE_COMPANY_CTE + r"""
SELECT
  diagnosis_scenario,
  diagnosis_status,
  suggested_industry_name,
  suggested_industry_code,
  match_confidence
FROM eligible_company
ORDER BY id;
"""

XLSX_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def load_env(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"").strip("'")
    return values


def run_psql_csv(sql: str, env_values: dict[str, str]) -> list[dict[str, str]]:
    command = [
        "psql",
        "-h",
        env_values.get("DB_HOST", "localhost"),
        "-p",
        env_values.get("DB_PORT", "5432"),
        "-U",
        env_values.get("DB_USER", "postgres"),
        "-d",
        env_values.get("DB_NAME", "industry_diagnosis"),
        "-v",
        "ON_ERROR_STOP=1",
        "--csv",
        "-c",
        sql,
    ]
    process_env = os.environ.copy()
    process_env["PGPASSWORD"] = env_values.get("DB_PASSWORD", "")
    result = subprocess.run(
        command,
        env=process_env,
        check=True,
        text=True,
        capture_output=True,
    )
    return list(csv.DictReader(result.stdout.splitlines()))


def _column_index(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha())
    index = 0
    for letter in letters:
        index = index * 26 + ord(letter.upper()) - 64
    return index - 1


def read_xlsx_first_sheet(path: Path) -> list[dict[str, str]]:
    with ZipFile(path) as zf:
        shared_strings = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for item in root.findall(".//main:si", XLSX_NS):
                shared_strings.append(
                    "".join(text.text or "" for text in item.findall(".//main:t", XLSX_NS))
                )
        sheet_xml = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        rows: list[list[str]] = []
        for row in sheet_xml.findall(".//main:sheetData/main:row", XLSX_NS):
            values: dict[int, str] = {}
            max_index = -1
            for cell in row.findall("main:c", XLSX_NS):
                index = _column_index(cell.attrib.get("r", "A"))
                max_index = max(max_index, index)
                value_node = cell.find("main:v", XLSX_NS)
                if value_node is None:
                    value = ""
                elif cell.attrib.get("t") == "s":
                    value = shared_strings[int(value_node.text or "0")]
                else:
                    value = value_node.text or ""
                values[index] = value
            rows.append([values.get(index, "") for index in range(max_index + 1)])
        headers = rows[0]
        return [dict(zip(headers, row)) for row in rows[1:]]


def build_comparison_rows(
    suspected_rows: list[dict[str, str]],
    state_grid_rows: list[dict[str, str]],
) -> list[dict[str, str]]:
    paths = reporting_statistics.build_state_grid_paths(state_grid_rows)
    results = []
    for row in suspected_rows:
        comparison = reporting_statistics.compare_state_grid_paths(row, paths)
        results.append(
            {
                "企业名称": row.get("企业名称", ""),
                "当前行业名称": row.get("当前行业名称", ""),
                "当前行业代码": row.get("当前行业代码", ""),
                "建议行业名称": row.get("建议行业名称", ""),
                "建议行业代码": row.get("建议行业代码", ""),
                "诊断场景": row.get("诊断场景", ""),
                **comparison,
            }
        )
    return results


def normalize_scene(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "未标注场景"
    compact = re.sub(r"\s+", "", text)
    match = re.fullmatch(r"场景([1-9])", compact)
    if match:
        return f"场景{match.group(1)}"
    if compact == "场景":
        return "场景2"
    return "未标注场景"


def build_scene_statistics(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    scenes: dict[str, dict[str, object]] = {}
    total = len(rows)
    for row in rows:
        scene = normalize_scene(row.get("diagnosis_scenario"))
        item = scenes.setdefault(
            scene,
            {
                "诊断场景": scene,
                "企业数量": 0,
                "正确": 0,
                "疑似错误": 0,
                "无法匹配": 0,
                "需人工复核": 0,
                "_confidence_sum": 0.0,
                "_confidence_count": 0,
            },
        )
        item["企业数量"] += 1
        status = reporting_statistics.normalize_diagnosis_status_for_reporting(row)
        if status in reporting_statistics.STATUS_COLUMNS:
            item[status] += 1
        try:
            confidence = float(row.get("match_confidence") or "")
        except ValueError:
            confidence = None
        if confidence is not None:
            item["_confidence_sum"] += confidence
            item["_confidence_count"] += 1

    result = []
    for scene, item in sorted(scenes.items(), key=lambda pair: pair[0]):
        confidence_count = int(item.pop("_confidence_count"))
        confidence_sum = float(item.pop("_confidence_sum"))
        item["占比"] = f"{int(item['企业数量']) / total * 100:.2f}%" if total else "0.00%"
        item["平均置信度"] = round(confidence_sum / confidence_count, 2) if confidence_count else ""
        ordered = {
            "诊断场景": item["诊断场景"],
            "企业数量": item["企业数量"],
            "占比": item["占比"],
            "正确": item["正确"],
            "疑似错误": item["疑似错误"],
            "无法匹配": item["无法匹配"],
            "需人工复核": item["需人工复核"],
            "平均置信度": item["平均置信度"],
        }
        result.append(ordered)
    return result


def count_blank_suggestion_suspected(rows: list[dict[str, str]]) -> int:
    return sum(
        1
        for row in rows
        if reporting_statistics.normalize_diagnosis_status_for_reporting(row) == "需人工复核"
        and (row.get("diagnosis_status") or row.get("诊断状态")) == "疑似错误"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=APP_DIR.parents[1] / "05_delivery" / "reporting_statistics",
        help="Directory for generated Markdown and CSV files.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=APP_DIR / ".env",
        help="Database .env file.",
    )
    args = parser.parse_args()

    env_values = load_env(args.env_file)
    category_source = run_psql_csv(CATEGORY_SQL, env_values)
    city_source = run_psql_csv(CITY_SQL, env_values)
    suspected_source = run_psql_csv(SUSPECTED_SQL, env_values)
    scene_source = run_psql_csv(SCENE_SQL, env_values)
    state_grid_source = read_xlsx_first_sheet(APP_DIR.parents[1] / "00_raw" / "全行业.xlsx")

    category_rows = reporting_statistics.build_category_statistics(category_source)
    city_rows = reporting_statistics.build_city_statistics(city_source)
    scene_rows = build_scene_statistics(scene_source)
    comparison_rows = build_comparison_rows(suspected_source, state_grid_source)
    blank_suggestion_suspected = count_blank_suggestion_suspected(category_source)
    layer_counts = {}
    for row in comparison_rows:
        level = row.get("首个不一致层级", "")
        layer_counts[level] = layer_counts.get(level, 0) + 1

    args.output_dir.mkdir(parents=True, exist_ok=True)
    reporting_statistics.write_csv(args.output_dir / "国标门类诊断状态统计.csv", category_rows)
    reporting_statistics.write_csv(args.output_dir / "地市诊断状态统计.csv", city_rows)
    reporting_statistics.write_csv(args.output_dir / "场景诊断状态统计.csv", scene_rows)
    reporting_statistics.write_csv(args.output_dir / "疑似错误国网层级比对明细.csv", comparison_rows)
    reporting_statistics.write_xlsx(
        args.output_dir / "福建省行业标签诊断汇报统计.xlsx",
        {
            "国标门类统计": category_rows,
            "地市统计": city_rows,
            "场景统计": scene_rows,
            "疑似错误层级比对": comparison_rows,
        },
    )
    report = reporting_statistics.render_management_report(category_rows, city_rows)
    report += "\n## 本次统计口径说明\n\n"
    report += "- 仅统计原始营销明细中具备有效企业证照号的企业：9 开头的 18 位统一社会信用代码或 15 位营业执照号。\n"
    report += "- 18 位个人身份证号、机关/事业单位/村委会/社会组织代码不纳入企业统计、不进入天眼查查询、不送入自动诊断。\n"
    report += "- 原始营销明细中统一社会信用代码/营业执照编码为空或明显无效的记录，不计入本次汇报统计。\n"
    report += "\n## 疑似错误国网层级比对结果\n\n"
    report += (
        f"- 口径修正：疑似错误但建议行业为空或为 `需人工复核` 的记录 {blank_suggestion_suspected} 条，"
        "已按 `需人工复核` 统计，不进入疑似错误层级比对。\n"
    )
    report += f"- 已输出疑似错误层级比对明细 {len(comparison_rows)} 条。\n"
    if layer_counts.get("无法比对", 0):
        report += (
            f"- 仍有 {layer_counts['无法比对']} 条无法比对，原因是原国网分类或建议分类无法在 `00_raw/全行业.xlsx` 中定位；"
            "本次抽查显示主要集中在原分类定位失败。\n"
        )
    report += "- 明细字段包括：共同上级行业、首个不一致层级、原国网行业路径、建议国网行业路径、国网层级比对说明。\n"
    report += "- 详见 `疑似错误国网层级比对明细.csv` 和 Excel 工作簿中的 `疑似错误层级比对` Sheet。\n"
    (args.output_dir / "福建省行业标签诊断汇报统计.md").write_text(
        report,
        encoding="utf-8",
    )
    print(args.output_dir)


if __name__ == "__main__":
    main()
