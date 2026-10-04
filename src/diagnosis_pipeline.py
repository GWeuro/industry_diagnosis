"""诊断流水线处理模块"""
import json
import sys
from pathlib import Path

from tqdm import tqdm
from utils.logger import setup_logger

from src.industry_matcher import IndustryMatcher
from src.agent_llm import LLMBackendError

logger = setup_logger("diagnosis_pipeline")

class DiagnosisPipeline:
    def __init__(self, data_dir="data"):
        self.data_dir = Path(data_dir)
        self.full_recompute_checkpoint_path = (
            self.data_dir / "runtime" / "diagnosis_full_recompute_checkpoint.json"
        )
        self.matcher = IndustryMatcher(data_dir=data_dir)

    def has_full_recompute_checkpoint(self, table_name="company_info"):
        checkpoint = self._load_full_recompute_checkpoint(table_name)
        return checkpoint is not None

    def _load_full_recompute_checkpoint(self, table_name):
        if not self.full_recompute_checkpoint_path.exists():
            return None
        try:
            with self.full_recompute_checkpoint_path.open("r", encoding="utf-8") as file:
                checkpoint = json.load(file)
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("读取全量重算断点失败，将从头开始：%s", e)
            return None

        if checkpoint.get("table_name") != table_name:
            return None
        return checkpoint

    def _save_full_recompute_checkpoint(self, table_name, last_seen_id, processed_count):
        self.full_recompute_checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint = {
            "table_name": table_name,
            "last_seen_id": int(last_seen_id or 0),
            "processed_count": int(processed_count or 0),
        }
        with self.full_recompute_checkpoint_path.open("w", encoding="utf-8") as file:
            json.dump(checkpoint, file, ensure_ascii=False, indent=2)

    def _clear_full_recompute_checkpoint(self):
        try:
            self.full_recompute_checkpoint_path.unlink()
        except FileNotFoundError:
            pass

    def run(self, db, table_name="company_info", force_recompute=False):
        """全新设计的断点续传/实时落库诊断流水线"""
        run_mode = "全量覆盖重算" if force_recompute else "断点续传/实时落库"
        logger.info("🚀 启动行业标签三层智能诊断引擎 (%s模式)...", run_mode)

        # 按实际诊断队列口径统计，避免把缺失/无效证照号的数据计入进度条。
        try:
            counts = db.get_diagnosis_progress_counts(table_name)
            total_count = counts.get("total_count", 0)
            scoped_total_count = counts.get("scoped_total_count", 0)
            raw_pending_count = counts.get("pending_count", 0)
            pending_count = scoped_total_count if force_recompute else raw_pending_count

            logger.info(
                f"📊 数据库当前总企业数: {total_count} 家 | 实际诊断范围: {scoped_total_count} 家 | "
                f"待诊断(含历史脏数据重刷): {raw_pending_count} 家 | 本次计划处理: {pending_count} 家 | "
                f"已有效完成: {scoped_total_count - raw_pending_count} 家"
            )
        except Exception as e:
            logger.warning(f"获取诊断进度数据失败: {e}")
            total_count = 0
            pending_count = 0

        checkpoint = self._load_full_recompute_checkpoint(table_name) if force_recompute else None
        checkpoint_processed_count = 0
        if checkpoint:
            checkpoint_processed_count = int(checkpoint.get("processed_count") or 0)
            logger.info(
                "检测到全量重算断点：将从 id>%s 继续，断点累计已处理 %s 家。",
                checkpoint.get("last_seen_id", 0),
                checkpoint_processed_count,
            )

        progress = tqdm(
            total=pending_count,
            desc="行业诊断进度",
            unit="家",
            dynamic_ncols=True,
            mininterval=1.0,
            file=sys.stdout,
            initial=min(checkpoint_processed_count, pending_count),
        )
        progress.refresh()
        processed_count = checkpoint_processed_count
        last_seen_id = int(checkpoint.get("last_seen_id") or 0) if checkpoint else (0 if force_recompute else None)
        completed_all_records = False

        try:
            while True:
                # 每次捞 500 条
                pending_records = db.get_pending_diagnosis_companies(
                    table_name,
                    limit=500,
                    include_completed=force_recompute,
                    after_id=last_seen_id,
                )
                if not pending_records:
                    logger.info("🎉 恭喜！数据库中所有企业的诊断已全部完成！")
                    completed_all_records = True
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
                    if force_recompute:
                        last_seen_id = record_id
                        self._save_full_recompute_checkpoint(table_name, last_seen_id, processed_count)
                    progress.update(1)

                    # 每跑 25 条汇报一次日志，日志文件里也能看到长期任务进度
                    if processed_count % 25 == 0 or (idx + 1) == len(pending_records):
                        logger.info(
                            f"  -> 总进度: 已诊断并安全存入 {processed_count} / {pending_count} 家；"
                            f"当前批次 {idx + 1} / {len(pending_records)} 家"
                        )
        except KeyboardInterrupt:
            logger.warning(
                "用户中断诊断流水线：本次已单条落库 %s 家，未处理记录保留原诊断结果，可继续运行模式7或重新运行模式6。",
                processed_count,
            )
            raise
        finally:
            progress.close()
            if force_recompute and completed_all_records:
                self._clear_full_recompute_checkpoint()
