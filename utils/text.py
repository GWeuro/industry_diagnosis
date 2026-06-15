"""Shared text cleaning and normalization utilities."""
import re
from typing import List, Optional


def clean_value(value: object) -> str:
    """Clean a raw value: strip whitespace and normalize empty/sentinel values to ''."""
    if value is None:
        return ""
    text = str(value).strip()
    if text in {"", "-", "nan", "None", "NaN", "null", "NULL"}:
        return ""
    return text


def split_candidates(raw_value: Optional[str]) -> List[str]:
    """Split a '||'-delimited string into a list of non-empty parts."""
    value = clean_value(raw_value)
    if not value:
        return []
    return [part.strip() for part in value.split("||") if part.strip()]


def normalize_name(value: object) -> str:
    """Normalize an industry name: clean, replace full-width parens, strip numbering."""
    text = clean_value(value)
    text = text.replace("\uff08", "(").replace("\uff09", ")")
    text = re.sub(r"^[\(]?[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341]+[\u3001.)]\s*", "", text)
    text = re.sub(r"^\d+[.\u3001]?\s*", "", text)
    text = re.sub(r"\s+", "", text)
    return text
