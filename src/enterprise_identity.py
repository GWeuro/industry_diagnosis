"""Enterprise certificate validation helpers."""
from __future__ import annotations

from datetime import datetime
import re


COMPANY_USCC_RE = re.compile(r"^9[0-9A-HJ-NPQRTUWXY]{17}$")
OLD_LICENSE_RE = re.compile(r"^[0-9]{15}$")
PERSON_ID_RE = re.compile(r"^[0-9]{17}[0-9X]$")
NON_COMPANY_NAME_RE = re.compile(
    r"(村民委员会|居民委员会|村委会|社区居民委员会|股份经济合作|经济合作社|村级集体|基层工会|宗教活动场所)"
)


def normalize_certificate_code(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip().upper()
    if text in {"", "NONE", "NAN", "NULL", "-", "--", "无", "暂无"}:
        return ""
    return re.sub(r"[^0-9A-Z]", "", text)


def is_person_identity_code(value: object) -> bool:
    code = normalize_certificate_code(value)
    if not PERSON_ID_RE.match(code):
        return False
    birth_date = code[6:14]
    try:
        datetime.strptime(birth_date, "%Y%m%d")
    except ValueError:
        return False
    return True


def has_valid_enterprise_certificate(value: object) -> bool:
    code = normalize_certificate_code(value)
    if not code or is_person_identity_code(code):
        return False
    return bool(COMPANY_USCC_RE.match(code) or OLD_LICENSE_RE.match(code))


def is_non_company_subject_name(value: object) -> bool:
    return bool(NON_COMPANY_NAME_RE.search(str(value or "").strip()))
