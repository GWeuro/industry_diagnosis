#!/usr/bin/env python3
"""Quick import verification for all refactored modules."""
import sys
sys.path.insert(0, "/home/gawain/projects/industry_diagnosis/03_code/app")

errors = []

try:
    from src.db_connection import ConnectionMixin, with_reconnect, normalize_diagnosis_scenario
    print("OK: db_connection")
except Exception as e:
    errors.append(f"FAIL: db_connection: {e}")
    print(f"FAIL: db_connection: {e}")

try:
    from src.db_schema import SchemaMixin
    print("OK: db_schema")
except Exception as e:
    errors.append(f"FAIL: db_schema: {e}")
    print(f"FAIL: db_schema: {e}")

try:
    from src.db_importer import ImporterMixin
    print("OK: db_importer")
except Exception as e:
    errors.append(f"FAIL: db_importer: {e}")
    print(f"FAIL: db_importer: {e}")

try:
    from src.db_diagnosis import DiagnosisMixin
    print("OK: db_diagnosis")
except Exception as e:
    errors.append(f"FAIL: db_diagnosis: {e}")
    print(f"FAIL: db_diagnosis: {e}")

try:
    from src.db_manager import DatabaseManager
    print("OK: db_manager (facade)")
except Exception as e:
    errors.append(f"FAIL: db_manager: {e}")
    print(f"FAIL: db_manager: {e}")

try:
    from utils.text import clean_value, split_candidates, normalize_name
    print("OK: utils.text")
except Exception as e:
    errors.append(f"FAIL: utils.text: {e}")
    print(f"FAIL: utils.text: {e}")

try:
    from src.reporting_statistics import build_category_statistics
    print("OK: reporting_statistics")
except Exception as e:
    errors.append(f"FAIL: reporting_statistics: {e}")
    print(f"FAIL: reporting_statistics: {e}")

try:
    from src.diagnosis_exporter import DiagnosisExporter
    print("OK: diagnosis_exporter")
except Exception as e:
    errors.append(f"FAIL: diagnosis_exporter: {e}")
    print(f"FAIL: diagnosis_exporter: {e}")

try:
    from src.industry_matcher import IndustryMatcher
    print("OK: industry_matcher")
except Exception as e:
    errors.append(f"FAIL: industry_matcher: {e}")
    print(f"FAIL: industry_matcher: {e}")

try:
    from src.diagnosis_pipeline import DiagnosisPipeline
    print("OK: diagnosis_pipeline")
except Exception as e:
    errors.append(f"FAIL: diagnosis_pipeline: {e}")
    print(f"FAIL: diagnosis_pipeline: {e}")

print(f"\n{'ALL IMPORTS OK' if not errors else f'{len(errors)} FAILURES'}")
