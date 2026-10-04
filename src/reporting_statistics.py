"""Management reporting statistics for industry diagnosis results."""
from __future__ import annotations

import csv
from collections import Counter
from html import escape
from pathlib import Path
from typing import Iterable, Mapping
from zipfile import ZIP_DEFLATED, ZipFile

from src.enterprise_identity import has_valid_enterprise_certificate
from utils.text import clean_value


CATEGORY_ORDER = [
    "制造业",
    "国标门类缺失",
    "批发和零售业",
    "房地产业",
    "住宿和餐饮业",
    "租赁和商务服务业",
    "科学研究和技术服务业",
    "居民服务、修理和其他服务业",
    "建筑业",
    "农、林、牧、渔业",
    "其他",
]

STATUS_COLUMNS = ["正确", "疑似错误", "需人工复核", "无法匹配"]

CITY_PREFIX = "国网福建省电力有限公司"
CITY_SUFFIX = "供电公司"
STATE_GRID_SOURCE_LEVELS = ["一级行业", "二级行业", "三级行业", "四级行业", "五级行业", "六级行业"]
STATE_GRID_REPORT_LEVELS = ["五级行业", "四级行业", "三级行业", "二级行业", "一级行业"]
STATE_GRID_LEVEL_ALIASES = {
    "五级行业": "一级行业",
    "四级行业": "二级行业",
    "三级行业": "三级行业",
    "二级行业": "四级行业",
    "一级行业": "五级行业",
    "六级行业": "总计层级",
}


def _clean(value: object) -> str:
    return clean_value(value)


def normalize_category(value: object) -> str:
    category = _clean(value) or "国标门类缺失"
    if category in CATEGORY_ORDER[:-1]:
        return category
    return "其他"


def normalize_status(value: object) -> str:
    status = _clean(value)
    if status in STATUS_COLUMNS:
        return status
    return ""


def _is_blank_suggestion(row: Mapping[str, object]) -> bool:
    has_suggestion_field = any(
        key in row
        for key in (
            "建议行业名称",
            "suggested_industry_name",
            "建议行业代码",
            "suggested_industry_code",
        )
    )
    if not has_suggestion_field:
        return False
    name = _clean(row.get("建议行业名称") or row.get("suggested_industry_name"))
    code = _clean(row.get("建议行业代码") or row.get("suggested_industry_code"))
    return not code and name in {"", "需人工复核"}


def normalize_diagnosis_status_for_reporting(row: Mapping[str, object]) -> str:
    status = normalize_status(row.get("diagnosis_status") or row.get("诊断状态"))
    if status == "疑似错误" and _is_blank_suggestion(row):
        return "需人工复核"
    return status


def normalize_city_name(value: object) -> str:
    city = _clean(value)
    if not city:
        return "未匹配地市"
    if city.startswith(CITY_PREFIX):
        city = city[len(CITY_PREFIX):]
    if city.endswith(CITY_SUFFIX):
        city = city[:-len(CITY_SUFFIX)]
    return city.strip() or "未匹配地市"


def normalize_industry_name(value: object) -> str:
    text = _clean(value)
    text = text.replace("（", "(").replace("）", ")")
    return "".join(text.split())


def get_certificate_value(row: Mapping[str, object]) -> object:
    for field_name in (
        "统一社会信用代码",
        "统一社会信用代码_营业执照编码",
        "统一社会信用代码、营业执照编码",
        "credit_code",
    ):
        if field_name in row:
            return row.get(field_name)
    return ""


def filter_rows_with_valid_enterprise_certificate(
    rows: Iterable[Mapping[str, object]],
) -> list[Mapping[str, object]]:
    return [
        row
        for row in rows
        if has_valid_enterprise_certificate(get_certificate_value(row))
    ]


def _empty_stat(label_name: str, label_value: str) -> dict[str, object]:
    row: dict[str, object] = {label_name: label_value, "企业数量": 0}
    for status in STATUS_COLUMNS:
        row[status] = 0
    return row


def build_category_statistics(rows: Iterable[Mapping[str, object]]) -> list[dict[str, object]]:
    counters = {category: Counter() for category in CATEGORY_ORDER}
    totals = Counter()
    for row in rows:
        category = normalize_category(row.get("国标行业门类"))
        status = normalize_diagnosis_status_for_reporting(row)
        totals[category] += 1
        if status:
            counters[category][status] += 1

    result = []
    for category in CATEGORY_ORDER:
        item = _empty_stat("国标门类", category)
        item["企业数量"] = totals[category]
        for status in STATUS_COLUMNS:
            item[status] = counters[category][status]
        result.append(item)
    return result


def build_city_statistics(rows: Iterable[Mapping[str, object]]) -> list[dict[str, object]]:
    counters: dict[str, Counter] = {}
    totals = Counter()
    for row in rows:
        city = normalize_city_name(row.get("地市") or row.get("city"))
        status = normalize_diagnosis_status_for_reporting(row)
        totals[city] += 1
        counters.setdefault(city, Counter())
        if status:
            counters[city][status] += 1

    result = []
    for city, count in sorted(
        totals.items(),
        key=lambda item: (item[0] == "未匹配地市", -item[1], item[0]),
    ):
        item = _empty_stat("地市", city)
        item["企业数量"] = count
        for status in STATUS_COLUMNS:
            item[status] = counters[city][status]
        result.append(item)
    return result


def build_state_grid_paths(rows: Iterable[Mapping[str, object]]) -> dict[str, dict[str, list[tuple[str, str, str]]]]:
    by_code: dict[str, list[tuple[str, str, str]]] = {}
    by_name: dict[str, list[tuple[str, str, str]]] = {}
    for row in rows:
        path: list[tuple[str, str, str]] = []
        for level in STATE_GRID_SOURCE_LEVELS:
            code = _clean(row.get(f"{level}代码"))
            name = _clean(row.get(level))
            if code or name:
                path.append((level, code, name))
        if not path:
            continue
        leaf = next(((level, code, name) for level, code, name in path if name), path[-1])
        leaf_code = leaf[1]
        leaf_name = normalize_industry_name(leaf[2])
        if leaf_code:
            by_code.setdefault(leaf_code, path)
        if leaf_name:
            by_name.setdefault(leaf_name, path)
    return {"by_code": by_code, "by_name": by_name}


def _resolve_state_grid_path(
    code: object,
    name: object,
    paths: Mapping[str, Mapping[str, list[tuple[str, str, str]]]],
) -> list[tuple[str, str, str]]:
    clean_code = _clean(code)
    if clean_code and clean_code in paths["by_code"]:
        return list(paths["by_code"][clean_code])
    clean_name = normalize_industry_name(name)
    if clean_name and clean_name in paths["by_name"]:
        return list(paths["by_name"][clean_name])
    return []


def _path_by_level(path: list[tuple[str, str, str]]) -> dict[str, str]:
    return {level: name for level, _code, name in path if name}


def _display_level(level: str) -> str:
    return STATE_GRID_LEVEL_ALIASES.get(level, level)


def _format_path(path: list[tuple[str, str, str]]) -> str:
    by_level = _path_by_level(path)
    return " > ".join(by_level[level] for level in STATE_GRID_REPORT_LEVELS if by_level.get(level))


def compare_state_grid_paths(
    row: Mapping[str, object],
    paths: Mapping[str, Mapping[str, list[tuple[str, str, str]]]],
) -> dict[str, str]:
    original_path = _resolve_state_grid_path(
        row.get("当前行业代码") or row.get("国网行业代码候选"),
        row.get("当前行业名称") or row.get("国网行业名称候选"),
        paths,
    )
    suggested_path = _resolve_state_grid_path(
        row.get("建议行业代码") or row.get("suggested_industry_code"),
        row.get("建议行业名称") or row.get("suggested_industry_name"),
        paths,
    )
    result = {
        "共同上级行业": "",
        "首个不一致层级": "",
        "原国网行业路径": _format_path(original_path),
        "建议国网行业路径": _format_path(suggested_path),
        "国网层级比对说明": "",
    }
    if _is_blank_suggestion(row):
        result["首个不一致层级"] = "无法比对"
        result["国网层级比对说明"] = "建议行业为空，需人工复核后再比对"
        return result
    if not original_path or not suggested_path:
        result["首个不一致层级"] = "无法比对"
        result["国网层级比对说明"] = "原分类或建议分类无法在国网全行业表中定位"
        return result

    original = _path_by_level(original_path)
    suggested = _path_by_level(suggested_path)
    last_same = ""
    for level in STATE_GRID_REPORT_LEVELS:
        original_value = original.get(level, "")
        suggested_value = suggested.get(level, "")
        if not original_value and not suggested_value:
            continue
        if original_value and suggested_value and original_value == suggested_value:
            last_same = f"{_display_level(level)}：{original_value}"
            continue
        result["共同上级行业"] = last_same
        result["首个不一致层级"] = _display_level(level)
        result["国网层级比对说明"] = (
            f"{last_same or '无共同上级'}一致，{_display_level(level)}开始不一致"
            if last_same else f"{_display_level(level)}开始不一致"
        )
        return result

    result["共同上级行业"] = last_same
    result["首个不一致层级"] = "完全一致"
    result["国网层级比对说明"] = "原分类与建议分类在国网行业路径上完全一致"
    return result


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _column_name(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _sheet_xml(rows: list[dict[str, object]]) -> str:
    headers = list(rows[0].keys()) if rows else []
    matrix = [headers] + [[row.get(header, "") for header in headers] for row in rows]
    row_xml = []
    for row_index, row in enumerate(matrix, start=1):
        cell_xml = []
        for col_index, value in enumerate(row):
            ref = f"{_column_name(col_index)}{row_index}"
            text = escape(str(value), quote=False)
            cell_xml.append(
                f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
            )
        row_xml.append(f'<row r="{row_index}">{"".join(cell_xml)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml)}</sheetData>'
        '</worksheet>'
    )


def write_xlsx(path: Path, sheets: Mapping[str, list[dict[str, object]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet_items = list(sheets.items())
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for idx in range(1, len(sheet_items) + 1)
    )
    workbook_sheets = "".join(
        f'<sheet name="{escape(name)}" sheetId="{idx}" r:id="rId{idx}"/>'
        for idx, (name, _) in enumerate(sheet_items, start=1)
    )
    workbook_rels = "".join(
        f'<Relationship Id="rId{idx}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{idx}.xml"/>'
        for idx in range(1, len(sheet_items) + 1)
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            f"{overrides}</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>',
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{workbook_sheets}</sheets></workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{workbook_rels}</Relationships>",
        )
        for idx, (_, rows) in enumerate(sheet_items, start=1):
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", _sheet_xml(rows))


def render_markdown_table(rows: list[dict[str, object]]) -> str:
    if not rows:
        return ""
    headers = list(rows[0].keys())
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(header, "")) for header in headers) + " |")
    return "\n".join(lines)


def render_management_report(
    category_rows: list[dict[str, object]],
    city_rows: list[dict[str, object]],
) -> str:
    total = sum(int(row["企业数量"]) for row in category_rows)
    matched_city_total = sum(
        int(row["企业数量"]) for row in city_rows if row["地市"] != "未匹配地市"
    )
    unmatched_city_total = sum(
        int(row["企业数量"]) for row in city_rows if row["地市"] == "未匹配地市"
    )
    return "\n\n".join(
        [
            "# 福建省行业标签诊断汇报统计",
            f"- 统计口径：数据库 `company_info` 当前诊断结果，共 {total} 家企业。",
            f"- 地市口径：按 `commercial_users.用户名` 聚合地市后关联，已匹配地市 {matched_city_total} 家，未匹配地市 {unmatched_city_total} 家。",
            "## 11 个国标门类分诊断状态",
            render_markdown_table(category_rows),
            "## 地市分诊断状态",
            render_markdown_table(city_rows),
        ]
    ) + "\n"
