import importlib.util
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "utils" / "path_bootstrap.py"
SPEC = importlib.util.spec_from_file_location("path_bootstrap", MODULE_PATH)
path_bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(path_bootstrap)


class PathBootstrapTest(unittest.TestCase):
    def test_ensure_dependency_src_on_path_uses_valid_candidate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            src_dir = Path(temp_dir) / "03_code" / "app" / "src"
            package_dir = src_dir / "data_value_common"
            package_dir.mkdir(parents=True)
            (package_dir / "__init__.py").write_text("", encoding="utf-8")

            resolved = path_bootstrap.ensure_dependency_src_on_path(
                module_name="data_value_common",
                candidate_roots=[Path(temp_dir)],
                env_var_names=[],
                fallback_src_paths=[],
            )

            self.assertEqual(resolved, src_dir)


if __name__ == "__main__":
    unittest.main()
