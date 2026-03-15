"""天眼查处理模块"""
import os, zipfile, shutil
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from utils.logger import setup_logger

logger = setup_logger("tianyancha_processor")

class TianyanchaProcessor:
    def __init__(self, download_dir="data/downloads", backup_dir="data/backup/processed", retention_days=90):
        self.download_dir = Path(download_dir)
        self.backup_dir = Path(backup_dir)
        self.retention_days = retention_days
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def process_all_files(self):
        all_data = []

        for file in list(self.download_dir.iterdir()):  # list() 避免迭代中途目录变化
            if not file.is_file():
                continue

            if file.suffix.lower() == '.zip':
                extract_dir = self.download_dir / file.stem
                extract_dir.mkdir(parents=True, exist_ok=True)
                try:
                    with zipfile.ZipFile(file, 'r') as z:
                        z.extractall(extract_dir)
                except Exception as e:
                    logger.error(f"解压 {file.name} 失败: {e}")
                    continue

                for exc in sorted(extract_dir.rglob('*.xls*')):
                    try:
                        df = pd.read_excel(exc, header=1, engine='openpyxl')
                        if not df.empty:
                            logger.info(f"  读取: {exc.name}，{len(df)} 行")
                            all_data.append(df)
                    except Exception as e:
                        logger.error(f"读取 Excel {exc} 失败: {e}")

                shutil.rmtree(extract_dir, ignore_errors=True)
                shutil.move(str(file), str(self.backup_dir / file.name))
                logger.info(f"✓ zip 处理完毕，已移至备份: {file.name}")

            elif file.suffix.lower() in ['.xlsx', '.xls']:
                try:
                    df = pd.read_excel(file, header=1, engine='openpyxl')
                    if not df.empty:
                        logger.info(f"  读取: {file.name}，{len(df)} 行")
                        all_data.append(df)
                except Exception as e:
                    logger.error(f"读取 Excel {file} 失败: {e}")
                shutil.move(str(file), str(self.backup_dir / file.name))

        if not all_data:
            return pd.DataFrame()

        combined = pd.concat(all_data, ignore_index=True)
        raw_count = len(combined)

        # ✅ 核心修复：按"原文件导入名称"去重，消除 zip 内多份 Excel 重复收录同一企业的问题
        # 优先保留非空的信用代码行（sort 后 keep='first'）
        dedup_col = '原文件导入名称'
        if dedup_col in combined.columns:
            # 有信用代码的行排在前面，去重时优先保留
            has_code = combined.get('统一社会信用代码', pd.Series(dtype=str))
            combined['_sort_key'] = has_code.apply(
                lambda x: 0 if (pd.notna(x) and str(x).strip() not in ['', '-']) else 1
            )
            combined = combined.sort_values('_sort_key').drop(columns=['_sort_key'])
            combined = combined.drop_duplicates(subset=[dedup_col], keep='first')
            combined = combined.reset_index(drop=True)
            dedup_count = len(combined)
            logger.info(f"✓ 去重完成: {raw_count} → {dedup_count} 条（移除 {raw_count - dedup_count} 条重复记录）")
        else:
            logger.warning(f"未找到列 '{dedup_col}'，跳过去重步骤，原始列名: {list(combined.columns[:5])}")

        return combined

    def cleanup_old_backups(self):
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        for f in self.backup_dir.iterdir():
            if f.is_file() and datetime.fromtimestamp(f.stat().st_mtime) < cutoff:
                f.unlink()
                logger.info(f"已清理过期备份: {f.name}")
