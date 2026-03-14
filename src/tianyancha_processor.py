"""天眼查处理模块"""
import os, zipfile, shutil
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from utils.logger import setup_logger
logger = setup_logger("tianyancha_processor")

class TianyanchaProcessor:
    def __init__(self, download_dir="data/downloads", backup_dir="data/processed_backup", retention_days=90):
        self.download_dir = Path(download_dir)
        self.backup_dir = Path(backup_dir)
        self.retention_days = retention_days
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def process_all_files(self):
        all_data = []
        for file in self.download_dir.iterdir():
            if not file.is_file(): continue
            if file.suffix.lower() == '.zip':
                extract_dir = self.download_dir / file.stem
                extract_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(file, 'r') as z: z.extractall(extract_dir)
                for exc in extract_dir.rglob('*.xls*'):
                    try:
                        df = pd.read_excel(exc, header=1, engine='openpyxl')
                        
                        if not df.empty: all_data.append(df)
                    except Exception as e:
                        logger.error(f"读取 Excel {exc} 失败: {e}")
                shutil.rmtree(extract_dir)
                shutil.move(str(file), str(self.backup_dir / file.name))
            elif file.suffix.lower() in ['.xlsx', '.xls']:
                try:
                    df = pd.read_excel(file, header=1, engine='openpyxl')
                    
                    if not df.empty: all_data.append(df)
                except Exception as e:
                    logger.error(f"读取 Excel {file} 失败: {e}")
                shutil.move(str(file), str(self.backup_dir / file.name))

        return pd.concat(all_data, ignore_index=True) if all_data else pd.DataFrame()

    def cleanup_old_backups(self):
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        for f in self.backup_dir.iterdir():
            if f.is_file() and datetime.fromtimestamp(f.stat().st_mtime) < cutoff:
                f.unlink()
