import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "enterprise_identity.py"
SPEC = importlib.util.spec_from_file_location("enterprise_identity", MODULE_PATH)
enterprise_identity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(enterprise_identity)

has_valid_enterprise_certificate = enterprise_identity.has_valid_enterprise_certificate
is_non_company_subject_name = enterprise_identity.is_non_company_subject_name
normalize_certificate_code = enterprise_identity.normalize_certificate_code


class EnterpriseIdentityTest(unittest.TestCase):
    def test_accepts_valid_uscc_and_old_business_license(self):
        self.assertTrue(has_valid_enterprise_certificate("91350121666893626B"))
        self.assertTrue(has_valid_enterprise_certificate("91350206303186068W"))
        self.assertTrue(has_valid_enterprise_certificate("123456789012345"))

    def test_rejects_blank_invalid_person_and_non_company_org_codes(self):
        self.assertFalse(has_valid_enterprise_certificate(""))
        self.assertFalse(has_valid_enterprise_certificate(None))
        self.assertFalse(has_valid_enterprise_certificate("0000570000"))
        self.assertFalse(has_valid_enterprise_certificate("350582197803212917"))
        self.assertFalse(has_valid_enterprise_certificate("35020619400725310X"))
        self.assertFalse(has_valid_enterprise_certificate("N2350104MF2642917B"))
        self.assertFalse(has_valid_enterprise_certificate("54350181B2347097XY"))
        self.assertFalse(has_valid_enterprise_certificate("11350181003685674X"))
        self.assertFalse(has_valid_enterprise_certificate("12350100488096041E"))

    def test_normalizes_noise_around_code(self):
        self.assertEqual(normalize_certificate_code(" 91350121-666893626B "), "91350121666893626B")

    def test_detects_non_company_subject_names(self):
        self.assertTrue(is_non_company_subject_name("福州市晋安区新店镇健康村民委员会"))
        self.assertTrue(is_non_company_subject_name("闽侯县上街镇沙堤村股份经济合作社"))
        self.assertFalse(is_non_company_subject_name("福建某某科技有限公司"))


if __name__ == "__main__":
    unittest.main()
