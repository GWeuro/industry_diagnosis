"""数据导出模块"""
import pandas as pd
from pathlib import Path
import xlwt
import os
import shutil
import time
from utils.logger import setup_logger

logger = setup_logger("data_exporter")

class DataExporter:
    def __init__(self, output_dir="data/export", backup_dir="data/backup/exported", batch_size=5000):
        self.output_dir = Path(output_dir)
        self.backup_dir = Path(backup_dir)
        self.batch_size = batch_size
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def export_to_excel_batches(self, data):
        """
        导出企业名称到批次 Excel 文件 (.xls 格式)
        利用老版二进制格式彻底绕过天眼查新版 xlsx 解析报错的 bug
        """
        # 导出前先将目标文件夹内的旧文件移动到备份目录
        for file_path in self.output_dir.iterdir():
            if file_path.is_file():
                try:
                    # 为了防止多次备份同一文件被覆盖，可以加个时间戳，或者直接覆盖
                    # 这里选择直接移动（如果同名则覆盖，或者加时间后缀）
                    timestamp = time.strftime("%Y%m%d_%H%M%S")
                    new_name = f"{file_path.stem}_{timestamp}{file_path.suffix}"
                    target_path = self.backup_dir / new_name
                    shutil.move(str(file_path), str(target_path))
                    logger.info(f"已将旧文件移至备份: {target_path.name}")
                except Exception as e:
                    logger.warning(f"无法移动旧文件 {file_path}: {e}")

        file_paths = []

        # 清理数据
        s = pd.Series(list(data)).fillna("").astype(str).str.strip()
        s = s[s != ""]
        valid_data = s.tolist()

        if not valid_data:
            logger.info("没有需要导出的新企业数据。")
            return file_paths

        for i in range(0, len(valid_data), self.batch_size):
            batch_num = i // self.batch_size + 1
            batch_data = valid_data[i:i + self.batch_size]

            filename = f"企业名称_批次{batch_num}_{i+1}_to_{min(i + self.batch_size, len(valid_data))}.xls"
            filepath = self.output_dir / filename

            # 使用 xlwt 创建经典的 .xls 二进制文件
            workbook = xlwt.Workbook(encoding='utf-8')
            worksheet = workbook.add_sheet('Sheet1')

            # 设置列宽
            worksheet.col(0).width = 256 * 35

            # 设置数据样式为纯文本（防止长数字变成科学计数法）
            style_data = xlwt.XFStyle()
            style_data.num_format_str = '@'

            # 直接逐行写入数据，从第 0 行开始（无表头）
            for row_idx, value in enumerate(batch_data, start=0):
                worksheet.write(row_idx, 0, value, style_data)

            # 保存为标准 biff8 二进制格式
            workbook.save(str(filepath))

            # 放开文件权限，确保 Windows 下复制或访问不受限
            try:
                os.chmod(str(filepath), 0o666)
            except Exception as e:
                logger.warning(f"设置文件权限失败: {e}")

            logger.info(f"✓ 批次 {batch_num} 已导出: {filepath} ({len(batch_data)} 条记录)")
            file_paths.append(str(filepath))

        return file_paths
