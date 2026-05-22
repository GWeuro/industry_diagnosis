"""诊断流水线处理模块"""
import sys
from tqdm import tqdm
from utils.logger import setup_logger

from src.industry_matcher import IndustryMatcher
from src.agent_llm import LLMBackendError

logger = setup_logger("diagnosis_pipeline")

class DiagnosisPipeline:
    def __init__(self, data_dir="data"):
        self.matcher = IndustryMatcher(data_dir=data_dir)

    def run(self, db, table_name="company_info"):
        """全新设计的断点续传/实时落库诊断流水线"""
        logger.info("🚀 启动行业标签三层智能诊断引擎 (断点续传/实时落库模式)...")

        # 【新增】：打印大盘透明度面板，揪出潜伏的脏数据
        try:
            res_total = db.execute_query(f"SELECT COUNT(*) as count FROM {table_name}", fetch="one")
            total_count = res_total['count'] if res_total else 0
            
            res_pending = db.execute_query(f"""
                SELECT COUNT(*) as count FROM {table_name}
                WHERE "suggested_industry_name" IS NULL 
                   OR TRIM("suggested_industry_name") = ''
                   OR "suggested_industry_name" IN ('nan', 'None', 'NaN', 'null', 'NULL')
                   OR "match_confidence" IS NULL
                   OR "match_confidence" = 0.0
            """, fetch="one")
            pending_count = res_pending['count'] if res_pending else 0
            
            logger.info(
                f"📊 数据库当前总企业数: {total_count} 家 | 待诊断(含历史脏数据重刷): {pending_count} 家 | 已有效完成: {total_count - pending_count} 家")
        except Exception as e:
            logger.warning(f"获取诊断进度数据失败: {e}")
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
