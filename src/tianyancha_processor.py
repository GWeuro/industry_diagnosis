"""天眼查处理模块"""
import os, zipfile, shutil, time
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from utils.logger import setup_logger

# 引入行业匹配器
from src.industry_matcher import IndustryMatcher

logger = setup_logger("tianyancha_processor")

class TianyanchaProcessor:
    def __init__(self, download_dir="data/downloads", backup_dir="data/backup/processed", retention_days=90):
        self.download_dir = Path(download_dir)
        self.backup_dir = Path(backup_dir)
        self.retention_days = retention_days
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

        # 初始化匹配器引擎
        self.matcher = IndustryMatcher(data_dir="data")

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

        # 按"原文件导入名称"去重，消除 zip 内多份 Excel 重复收录同一企业的问题
        dedup_col = '原文件导入名称'
        if dedup_col in combined.columns:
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

    def run_diagnosis_pipeline(self, db, table_name="company_info", mode="incremental"):
        """全新设计的断点续传/实时落库诊断流水线 (内存 ID 分发版)"""
        if mode == "full":
            logger.warning("⚠️ 全量解析模式已开启：正在清空所有历史诊断结果...")
            db.reset_all_diagnosis(table_name)

        logger.info(f"🚀 启动行业标签三层智能诊断引擎 ({'全量' if mode=='full' else '增量'}模式)...")

        all_pending_ids = db.get_pending_diagnosis_ids(table_name)
        total_pending = len(all_pending_ids)

        if total_pending == 0:
            logger.info("🎉 恭喜！当前没有任何需要诊断或重试的企业。")
            return

        logger.info(f"📊 扫描完毕：本次流水线共需要处理 {total_pending} 家企业。")

        batch_size = 500
        global_processed = 0

        for i in range(0, total_pending, batch_size):
            batch_ids = all_pending_ids[i : i + batch_size]
            records = db.get_companies_by_ids(table_name, batch_ids)

            for row in records:
                record_id = row['id']
                company_name = str(row.get('系统匹配企业名称') or row.get('原文件导入名称') or '')

                # 严格按照算法需求，把国标四个层级组装成字典
                # 提取完整的国标四级字典
                ns_levels = {
                    "门类": str(row.get('国标行业门类', '')).strip(),
                    "大类": str(row.get('国标行业大类', '')).strip(),
                    "中类": str(row.get('国标行业中类', '')).strip(),
                    "小类": str(row.get('国标行业小类', '')).strip()
                }

                b_scope = str(row.get('经营范围') or '')
                if b_scope in ['nan', 'None']: b_scope = ''

                if not company_name and not any(ns_levels.values()) and not b_scope:
                    db.update_single_diagnosis(table_name, record_id, is_empty=True)
                else:
                    # 【修改】：同时提取原本的国网名称和代码
                    current_sg_name = str(row.get('原国网行业名称') or row.get('原文件导入名称') or '')
                    current_sg_code = str(row.get('原国网行业代码') or '')

                    # 传入 ns_levels 字典和 current_sg_code
                    res = self.matcher.match(company_name, ns_levels, b_scope, current_sg_name, current_sg_code)
                    db.update_single_diagnosis(table_name, record_id, res)

                    if res:
                        logger.info(
                            f"    └── 🎯 诊断结论: [{res.suggested_industry_name}] (得分:{res.match_confidence}) | 原因: {res.diagnosis_explanation}")

                    import time
                    time.sleep(2.0)

                global_processed += 1

                if global_processed % 5 == 0 or global_processed == total_pending:
                    percentage = (global_processed / total_pending) * 100
                    logger.info(f"  -> ⏱️ 全局进度: {global_processed} / {total_pending} ({percentage:.2f}%) | 刚刚处理: {company_name}")