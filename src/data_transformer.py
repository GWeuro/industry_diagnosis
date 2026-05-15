import pandas as pd
import os
from pathlib import Path
from pandas.api.types import is_object_dtype, is_string_dtype
from utils.logger import setup_logger

logger = setup_logger("data_transformer")

TARGET_COLUMNS = ['地市', '区县', '供电所', '用户名', '客户名', '行业代码', '行业名称', '统一社会信用代码_营业执照编码']

COLUMN_ALIASES = {
    '地市': ['地市', '市', '城市', 'city'],
    '区县': ['区县', '县', '区', 'county', 'district'],
    '供电所': ['供电所', '供电营业所', '营业所', 'station'],
    '用户名': ['用户名', '户名', '用电客户名称', '用户名称', 'user_name'],
    '客户名': ['客户名', '客户名称', '企业名称', '公司名称', 'company_name', 'customer_name', '单位名称', '用电单位'],
    '行业代码': ['行业代码', '国标行业代码', '行业编码', 'industry_code'],
    '行业名称': ['行业名称', '国标行业名称', 'industry_name'],
    '统一社会信用代码_营业执照编码': ['统一社会信用代码_营业执照编码', '统一社会信用代码', '营业执照', '营业执照编码', '信用代码', '社会信用代码', '统一代码', 'credit_code']
}

class DataTransformer:
    def __init__(self, target_columns=TARGET_COLUMNS, column_aliases=COLUMN_ALIASES):
        self.target_columns = target_columns
        self.column_aliases = column_aliases

    @staticmethod
    def _remove_cell_linebreaks(df: pd.DataFrame) -> pd.DataFrame:
        """清除单元格内换行，保证 CSV 物理行数与数据记录数一致。"""
        for col in df.columns:
            series = df[col]
            if is_object_dtype(series) or is_string_dtype(series):
                cleaned = series.astype("string").str.replace(r"[\n\r]+", " ", regex=True).str.strip()
                df[col] = cleaned.where(series.notna(), series)
        return df
        
    def guess_column(self, col_name: str) -> str:
        col_name_clean = str(col_name).strip().lower()
        
        # 1. 优先完全匹配
        for target in self.target_columns:
            if target == col_name_clean:
                return target
                
        # 2. 别名匹配
        for target, aliases in self.column_aliases.items():
            for alias in aliases:
                if alias == col_name_clean or alias in col_name_clean or col_name_clean in alias:
                    return target
        return None

    def _process_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """对单个 Dataframe 进行标准化的核心逻辑"""
        # 清洗列名
        df.columns = [str(col).strip().replace('\n', '').replace('\r', '') for col in df.columns]
        
        original_columns = list(df.columns)
        mapped_columns = {}
        for col in original_columns:
            target = self.guess_column(col)
            if target and target not in mapped_columns.values():
                mapped_columns[col] = target
                logger.info(f"匹配列: '{col}' -> '{target}'")
                
        # 兜底：如果用户名或客户名缺少一个，但是另一个存在，可以互相复制
        if '用户名' in mapped_columns.values() and '客户名' not in mapped_columns.values():
            for k, v in mapped_columns.items():
                if v == '用户名':
                    mapped_columns[f"{k}_copy"] = '客户名'
                    df[f"{k}_copy"] = df[k]
                    break
        elif '客户名' in mapped_columns.values() and '用户名' not in mapped_columns.values():
            for k, v in mapped_columns.items():
                if v == '客户名':
                    mapped_columns[f"{k}_copy"] = '用户名'
                    df[f"{k}_copy"] = df[k]
                    break
                    
        df = df.rename(columns=mapped_columns)
        
        # --- 核心清理：清除数据单元格内的换行符 ---
        df = self._remove_cell_linebreaks(df)
        
        final_df = pd.DataFrame()
        for target_col in self.target_columns:
            if target_col in df.columns:
                if isinstance(df[target_col], pd.DataFrame):
                    # 如果重命名后出现了多列同名，取第一列
                    final_df[target_col] = df[target_col].iloc[:, 0]
                else:
                    final_df[target_col] = df[target_col]
            else:
                final_df[target_col] = ''
                
        return final_df

    def transform_file(self, input_file: str, output_file: str = None) -> str:
        input_path = Path(input_file)
        if not input_path.exists():
            raise FileNotFoundError(f"未找到输入文件: {input_file}")
            
        logger.info(f"开始读取文件并进行格式转换 (支持多 Sheet & 表头清洗): {input_file}")
        
        all_dfs = []
        if input_path.suffix.lower() == '.csv':
            try:
                df = pd.read_csv(input_path, encoding='utf-8')
            except UnicodeDecodeError:
                df = pd.read_csv(input_path, encoding='gbk')
            if not df.empty:
                all_dfs.append(df)
        else:
            # 读取所有 sheet，结果为 dict: {sheet_name: dataframe}
            sheets_dict = pd.read_excel(input_path, engine='openpyxl', sheet_name=None)
            for sheet_name, df in sheets_dict.items():
                if not df.empty:
                    logger.info(f"正在从 Sheet '{sheet_name}' 读取数据...")
                    all_dfs.append(df)
            
        if not all_dfs:
            raise ValueError("文件内容为空，无法转换。")
            
        # 处理每一个 df
        processed_dfs = []
        for df in all_dfs:
            standard_df = self._process_dataframe(df)
            processed_dfs.append(standard_df)
            
        # 合并所有 Sheet 的结果
        final_df = pd.concat(processed_dfs, ignore_index=True)
        final_df = self._remove_cell_linebreaks(final_df)
        
        if not output_file:
            output_file = input_path.parent / f"transformed_{input_path.stem}.csv"
            
        # 转换为 csv 时避免生成不必要的索引
        final_df.to_csv(output_file, index=False, encoding='utf-8')
        logger.info(f"格式转换完成 (合并了 {len(all_dfs)} 个 Sheet)，最终数据量: {len(final_df)} 行")
        logger.info(f"文件已保存至: {output_file}")
        return str(output_file)
