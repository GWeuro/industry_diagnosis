import importlib.util
import csv
import tempfile
import unittest
from pathlib import Path

import pandas as pd


MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "data_transformer.py"
SPEC = importlib.util.spec_from_file_location("data_transformer", MODULE_PATH)
data_transformer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(data_transformer)


class DataTransformerTest(unittest.TestCase):
    def test_process_dataframe_removes_newlines_from_string_dtype_columns(self):
        df = pd.DataFrame(
            {
                "地市": pd.Series(["福州\n供电"], dtype="string"),
                "客户名": pd.Series(["张三\r\n公司"], dtype="string"),
                "统一社会信用代码": pd.Series(['"\n91350000123456789X"'], dtype="string"),
            }
        )

        result = data_transformer.DataTransformer()._process_dataframe(df)

        self.assertEqual(result.loc[0, "地市"], "福州 供电")
        self.assertEqual(result.loc[0, "客户名"], "张三 公司")
        self.assertEqual(result.loc[0, "用户名"], "张三 公司")
        self.assertEqual(result.loc[0, "统一社会信用代码_营业执照编码"], '" 91350000123456789X"')
        self.assertFalse(result.astype(str).stack().str.contains(r"[\r\n]", regex=True).any())

    def test_transform_file_preserves_source_data_rows_when_values_look_like_headers(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.csv"
            output_path = Path(tmp_dir) / "output.csv"
            input_path.write_text(
                "地市,客户名,统一社会信用代码\n"
                "福州,客户名称,91350000123456789X\n"
                "厦门,\"张三\n公司\",91350000987654321X\n",
                encoding="utf-8",
            )

            data_transformer.DataTransformer().transform_file(str(input_path), str(output_path))

            raw = output_path.read_bytes()
            with output_path.open("r", encoding="utf-8", newline="") as output_file:
                records = list(csv.reader(output_file))

            self.assertEqual(len(records), 3)
            self.assertEqual(raw.count(b"\n"), 3)
            self.assertEqual(records[1][4], "客户名称")
            self.assertEqual(records[2][4], "张三 公司")


if __name__ == "__main__":
    unittest.main()
