"""天眼查处理模块"""
import os, sys, zipfile, shutil
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from tqdm import tqdm
from utils.logger import setup_logger

# 【新增】引入行业匹配器
from src.industry_matcher import IndustryMatcher
from src.agent_llm import LLMBackendError

logger = setup_logger("tianyancha_processor")

class TianyanchaProcessor:
    def __init__(self, download_dir="data/downloads", backup_dir="data/backup/processed", retention_days=90):
        self.download_dir = Path(download_dir)
        self.backup_dir = Path(backup_dir)
        self.retention_days = retention_days
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

        # 【新增】初始化匹配器引擎 (按您的设计放置于根目录下或data目录下均可，这里使用我们之前设定的data目录)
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

    def run_diagnosis_pipeline(self, db, table_name="company_info"):
        """全新设计的断点续传/实时落库诊断流水线"""
        logger.info("🚀 启动行业标签三层智能诊断引擎 (断点续传/实时落库模式)...")

        # 【新增】：打印大盘透明度面板，揪出潜伏的脏数据
        try:
            db.cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            total_count = db.cursor.fetchone()[0]
            db.cursor.execute(f"""
                SELECT COUNT(*) FROM {table_name}
                WHERE "suggested_industry_name" IS NULL 
                   OR TRIM("suggested_industry_name") = ''
                   OR "suggested_industry_name" IN ('nan', 'None', 'NaN', 'null', 'NULL')
                   OR "match_confidence" IS NULL
                   OR "match_confidence" = 0.0
            """)
            pending_count = db.cursor.fetchone()[0]
            logger.info(
                f"📊 数据库当前总企业数: {total_count} 家 | 待诊断(含历史脏数据重刷): {pending_count} 家 | 已有效完成: {total_count - pending_count} 家")
        except Exception:
            total_count = 0
            pending_count = 0

        progress = tqdm(
            total=pending_count,
            desc="行业诊断进度",
            unit="家",
            dynamic_ncols=True,
            mininterval=1.0,
            file=sys.stdout,
        )
        progress.refresh()
        processed_count = 0

        try:
            while True:
                # 每次捞 500 条
                pending_records = db.get_pending_diagnosis_companies(table_name, limit=500)
                if not pending_records:
                    logger.info("🎉 恭喜！数据库中所有企业的诊断已全部完成！")
                    break

                logger.info(f"⏳ 扫描到库中有待诊断企业，开始本批次 {len(pending_records)} 家的逐一处理...")
                for idx, row in enumerate(pending_records):
                    record_id = row['id']
                    company_name = str(row.get('系统匹配企业名称') or row.get('原文件导入名称') or '')
                    tianyancha_industries = {
                        '国标行业门类': row.get('国标行业门类'),
                        '国标行业大类': row.get('国标行业大类'),
                        '国标行业中类': row.get('国标行业中类'),
                        '国标行业小类': row.get('国标行业小类'),
                    }
                    has_tianyancha_industry = any(
                        str(value).strip() not in ['', 'nan', 'None', 'NaN', 'null', 'NULL']
                        for value in tianyancha_industries.values()
                        if value is not None
                    )

                    b_scope = str(row.get('经营范围') or '')
                    if b_scope in ['nan', 'None']: b_scope = ''

                    current_sg_name = str(row.get('国网行业名称候选') or '')
                    if current_sg_name in ['nan', 'None']:
                        current_sg_name = ''

                    current_sg_code = str(row.get('国网行业代码候选') or '')
                    if current_sg_code in ['nan', 'None']:
                        current_sg_code = ''

                    progress.set_postfix_str(f"当前: {company_name[:18] or record_id}")
                    progress.refresh()

                    if not company_name and not has_tianyancha_industry and not b_scope and not current_sg_name:
                        db.update_single_diagnosis(table_name, record_id, is_empty=True)
                    else:
                        try:
                            res = self.matcher.match(
                                company_name,
                                tianyancha_industries,
                                b_scope,
                                current_sg_name=current_sg_name,
                                current_sg_code=current_sg_code,
                            )
                        except LLMBackendError as e:
                            logger.error(
                                "LLM 后端不可用，诊断流水线暂停。当前企业不会落库为已诊断，可修复后用模式7续跑。企业=%s, 错误=%s",
                                company_name,
                                e,
                            )
                            raise
                        db.update_single_diagnosis(table_name, record_id, res)

                    processed_count += 1
                    progress.update(1)

                    # 每跑 25 条汇报一次日志，日志文件里也能看到长期任务进度
                    if processed_count % 25 == 0 or (idx + 1) == len(pending_records):
                        logger.info(
                            f"  -> 总进度: 已诊断并安全存入 {processed_count} / {pending_count} 家；"
                            f"当前批次 {idx + 1} / {len(pending_records)} 家"
                        )
        finally:
            progress.close()
