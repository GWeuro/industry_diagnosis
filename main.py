#!/usr/bin/env python3
import sys
import time
import os
from pathlib import Path

# ==========================================================
# 【终极路径修复】强制将当前工作目录切换到 main.py 所在的 app 目录
# 这样项目中所有的 "data/export", "data/downloads" 等相对路径就绝对不会跑偏了
BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)
# ==========================================================

from utils.path_bootstrap import ensure_dependency_src_on_path

ensure_dependency_src_on_path(
    module_name="data_value_common",
    candidate_roots=[
        Path("/home/gawain/projects/DataValue_Knowledge/20_Product/data_value_common"),
        Path("/home/gawain/projects/data_value_common"),
    ],
    env_var_names=["DATA_VALUE_COMMON_ROOT", "DATA_VALUE_COMMON_SRC"],
    fallback_src_paths=[],
)

from config.database import (
    DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME,
    TABLE_COMMERCIAL_USERS, TABLE_COMPANY_INFO,
    BATCH_SIZE, BACKUP_RETENTION_DAYS, API_AUTO_THRESHOLD,
)
from src.db_manager import DatabaseManager
from src.diagnosis_exporter import DiagnosisExporter
from src.diagnosis_pipeline import DiagnosisPipeline
from data_value_common.scenarios.enterprise.tianyancha import (
    TianyanchaAPIClient,
    TianyanchaBatchExporter,
    TianyanchaReportProcessor,
)
from utils.logger import setup_logger


def print_separator(title):
    print("\n" + "=" * 60)
    print(f" {title}")
    print("=" * 60)


def ask_yes_no(prompt):
    """强制要求输入 y 或 n，空回车不被接受"""
    while True:
        choice = input(prompt).strip().lower()
        if choice in ['y', 'n']:
            return choice
        print("   ⚠️  请输入 y 或 n，不支持直接回车跳过！")


def ask_import_scope():
    """要求操作者明确选择增量或全量快照，避免误下架。"""
    while True:
        choice = input("请选择导入范围 (1=增量导入 / 2=全量快照): ").strip()
        if choice == '1':
            return False
        if choice == '2':
            return True
        print("   ⚠️  请输入 1 或 2。")


def main():
    cli_args = sys.argv[1:]
    full_snapshot = '--full-snapshot' in cli_args
    positional_args = [arg for arg in cli_args if arg != '--full-snapshot']
    db = DatabaseManager(DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME)
    try:
        db.create_database_if_not_exists()
        db.connect()
        db.create_commercial_users_table(TABLE_COMMERCIAL_USERS)
        db.create_company_info_table(TABLE_COMPANY_INFO)

        print("\n企业数据处理流水线启动")
        print("请选择运行模式:")
        print(" 1. 完整流程 (导入去重 -> 提取导出 -> API自动解析入库)")
        print(" 2. 仅第一部分 (导入数据 -> 提取名称 -> 生成上传批次)")
        print(" 3. 仅第二部分 (提示天眼查手动操作流程)")
        print(" 4. 仅第二部分 (调用 API 自动处理并入库)")
        print(" 5. 仅第三部分 (解析手工下载报告 -> 自动去重入库)")
        print(" 6. 重算当前有效企业行业诊断 (逐条覆盖，可断点续跑)")
        print(" 7. 继续未完成行业诊断 (断点续传，不清空旧结果)")
        print(" 8. 仅生成 Excel 诊断报告")
        print(" 9. 自动转换导入文件格式 (任意格式 -> 标准 CSV)")
        
        if positional_args:
            mode = positional_args[0].strip()
            print(f"\n✓ 已从菜单接收选项: {mode}")
        else:
            mode = input("\n输入选项(1/2/3/4/5/6/7/8/9): ").strip()

        run_api = False      # 是否进入 API 处理环节
        api_use_list = False # True=直接用内存列表调API；False=读取 export 文件调API
        enterprises = []
        num_extracted = 0

        # ---------------------------------------------------------
        # 第一部分：导入 -> 去重 -> 提取 -> 拆分打包
        # ---------------------------------------------------------
        if mode in ['1', '2']:
            print_separator("第一部分: 数据入库与拆分打包")

            if full_snapshot:
                print("✓ 已启用全量快照导入：缺失于本次名单的当前活跃企业将被逻辑下架。")
            else:
                print("导入范围：1. 增量导入（不下架既有企业）  2. 全量快照（下架本期名单外企业）")
                full_snapshot = ask_import_scope()

            # 获取当前 main.py 所在的绝对路径的父目录
            BASE_DIR = Path(__file__).resolve().parent
            # 拼接出绝对可靠的默认文件路径
            data_dir = BASE_DIR / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            
            default_filename = "import_data.csv"
            print(f"\n📂 数据导入配置 (默认目录: {data_dir})")
            
            user_input = ""
            if len(positional_args) > 1:
                user_input = positional_args[1].strip()
                print(f"✓ 已从参数接收导入文件名: {user_input}")
            else:
                try:
                    user_input = input(f"请输入待导入的文件名 (默认: {default_filename}, 直接回车确认): ").strip()
                except (EOFError, KeyboardInterrupt):
                    print(f"\n[自动回退] 无法读取交互输入，使用默认文件: {default_filename}")
                    user_input = ""
            
            filename = user_input if user_input else default_filename
            # 如果输入的是绝对路径或带有路径分隔符，则直接使用；否则拼接默认目录
            if os.path.isabs(filename) or "/" in filename or "\\" in filename:
                data_file = Path(filename)
            else:
                data_file = data_dir / filename

            if data_file.exists():
                print(f"✓ 准备读取文件: {data_file}")
                if data_file:
                    print("\n[1/3] 正在导入源数据到 PostgreSQL (自动去重)...")
                    if full_snapshot:
                        def confirm_snapshot(preview):
                            print("\n📊 全量快照预览（尚未写入）:")
                            print(f"   - 读取总行数: {preview['total']}")
                            print(f"   - 去重后本期活跃: {preview['active_after_import']}")
                            if preview.get('non_company_filtered', 0):
                                print(f"   - 已过滤非企业主体: {preview['non_company_filtered']}")
                            print(f"   - 拟逻辑下架: {preview['deactivate_count']}")
                            return ask_yes_no("确认应用此全量快照？(y/n): ") == 'y'

                        stats = db.import_full_snapshot_to_db(
                            str(data_file), TABLE_COMMERCIAL_USERS, confirm_snapshot
                        )
                    else:
                        stats = db.import_data_to_db(str(data_file), TABLE_COMMERCIAL_USERS)
                    if isinstance(stats, dict):
                        print("\n📊 入库统计报告:")
                        print(f"   - 读取总行数: {stats.get('total', 0)}")
                        print(f"   - 去重后行数: {stats.get('unique', 0)}")
                        print(f"   - 实际新插入: {stats.get('inserted', 0)}")
                        print(f"   - 覆盖旧数据: {stats.get('updated', 0)}")
                        if full_snapshot:
                            print(f"   - 本期活跃企业: {stats.get('active_after_import', 0)}")
                            print(f"   - 逻辑下架企业: {stats.get('deactivated', 0)}")
                            if stats.get('cancelled'):
                                print("   - 已取消：旧活跃范围未改变。")
                                return
                        if stats.get('error', 0) > 0:
                            print(f"   - ❌ 错误跳过: {stats.get('error', 0)} (详情请查看 logs/)")
            else:
                print(f"❌ 未找到文件: {data_file}，将跳过导入步骤。")

            print("\n[2/3] 从数据库中提取纯企业名称...")
            enterprises = db.extract_enterprise_names(TABLE_COMMERCIAL_USERS, auto_mark=False)
            num_extracted = len(enterprises)
            print(f"✓ 成功识别并提取待查企业名称: {num_extracted} 家")
            print(f"   (当前阈值: {API_AUTO_THRESHOLD} 家)")

            if num_extracted == 0:
                print("\n✓ 第一部分完成！没有新的待查企业。")

            # =========================================================
            # 低于阈值
            # =========================================================
            elif num_extracted < API_AUTO_THRESHOLD:
                if mode == '1':
                    # 模式1 + 低于阈值：静默直接调 API，不询问
                    print(f"\n[3/3] 企业数量 ({num_extracted}) 低于阈值 ({API_AUTO_THRESHOLD})，自动调用 API 处理...")
                    run_api = True
                    api_use_list = True

                elif mode == '2':
                    # 模式2 + 低于阈值：询问用户
                    ans = ask_yes_no(
                        f"\n提示: 待查企业较少 ({num_extracted} 家，低于阈值 {API_AUTO_THRESHOLD})，"
                        f"是否转为直接调用 API 自动处理？(y/n): "
                    )
                    if ans == 'y':
                        print("✓ 将直接调用 API 处理，跳过文件生成步骤。")
                        run_api = True
                        api_use_list = True
                    else:
                        print("\n[3/3] 正在打包成上传专用 Excel...")
                        exporter = TianyanchaBatchExporter(
                            output_dir="data/export",
                            backup_dir="data/backup/exported",
                            batch_size=BATCH_SIZE,
                        )
                        file_paths = exporter.export(enterprises, archive_old=True)
                        if file_paths:
                            db.mark_enterprises_as_exported(TABLE_COMMERCIAL_USERS, enterprises)
                            print(f"✓ 第一部分完成！共生成 {len(file_paths)} 个文件，保存在 'data/export' 目录。")
                        else:
                            enterprises = []
                            print("⚠️  文件生成失败，企业未标记为已导出，下次可重试。")

            # =========================================================
            # 高于或等于阈值
            # =========================================================
            else:
                if mode == '1':
                    # 模式1 + 高于阈值：先生成文件，再询问是否调用 API
                    print("\n[3/3] 正在打包成上传专用 Excel...")
                    exporter = TianyanchaBatchExporter(
                        output_dir="data/export",
                        backup_dir="data/backup/exported",
                        batch_size=BATCH_SIZE,
                    )
                    file_paths = exporter.export(enterprises, archive_old=True)
                    if file_paths:
                        print(f"✓ 共生成 {len(file_paths)} 个文件，保存在 'data/export' 目录。")
                        ans = ask_yes_no(
                            f"\n⚠️ 提示: 共 {num_extracted} 家企业（高于阈值 {API_AUTO_THRESHOLD}）。\n"
                            f"预计将消耗天眼查 API 余额 {num_extracted} 次。\n"
                            f"是否继续调用 API 自动入库？(y/n): "
                        )
                        if ans == 'y':
                            run_api = True
                            # 走文件路径，api_use_list 保持 False
                        else:
                            # 用户选手动，文件已生成，打标
                            db.mark_enterprises_as_exported(TABLE_COMMERCIAL_USERS, enterprises)
                            print("已取消 API 调用，文件已打标。请后续选择选项 3 进行手工跑批。")
                    else:
                        enterprises = []
                        print("⚠️  文件生成失败，企业未标记为已导出，下次可重试。")

                elif mode == '2':
                    # 模式2 + 高于阈值：静默直接生成文件，不询问
                    print(f"\n[3/3] 企业数量 ({num_extracted}) 高于阈值 ({API_AUTO_THRESHOLD})，直接打包导出...")
                    exporter = TianyanchaBatchExporter(
                        output_dir="data/export",
                        backup_dir="data/backup/exported",
                        batch_size=BATCH_SIZE,
                    )
                    file_paths = exporter.export(enterprises, archive_old=True)
                    if file_paths:
                        db.mark_enterprises_as_exported(TABLE_COMMERCIAL_USERS, enterprises)
                        print(f"✓ 第一部分完成！共生成 {len(file_paths)} 个文件，保存在 'data/export' 目录。")
                    else:
                        enterprises = []
                        print("⚠️  文件生成失败，企业未标记为已导出，下次可重试。")

        # ---------------------------------------------------------
        # 第二部分：天眼查 API 自动处理
        # ---------------------------------------------------------
        if mode == '4' or run_api:
            print_separator("第二部分: 调用 API 自动处理")
            api_client = TianyanchaAPIClient()

            if api_use_list and enterprises:
                # 低于阈值路径：直接用内存列表，不依赖文件
                df_api = api_client.process_enterprise_list(enterprises)
            else:
                # 高于阈值路径或模式4：读取 data/export 批次文件
                df_api = api_client.process_export_files("data/export", "data/backup/exported")

            if not df_api.empty:
                print(f"\n共通过 API 解析出 {len(df_api)} 条企业信息，准备进行入库...")
                stats = db.upsert_company_info(df_api, TABLE_COMPANY_INFO)
                print("\n📊 天眼查 API 数据入库统计:")
                print(f"   - 全新插入记录: {stats.get('inserted', 0)}")
                print(f"   - 匹配更新记录: {stats.get('updated', 0)}")
                print(f"   - 缺失关键字段跳过: {stats.get('skipped', 0)}")
                if stats.get('errors', 0) > 0:
                    print(f"   - ❌ 执行异常错误: {stats.get('errors', 0)} (请查看 logs/)")

                # API 入库完成后才打标
                if '原文件导入名称' in df_api.columns:
                    processed_names = df_api['原文件导入名称'].dropna().tolist()
                    if processed_names:
                        db.mark_enterprises_as_exported(TABLE_COMMERCIAL_USERS, processed_names)
            else:
                print("提示: 在 data/export/ 目录中未找到数据，或 API 被中止。")

        # ---------------------------------------------------------
        # 第二部分(备用)：人工干预提示 (网页操作)
        # ---------------------------------------------------------
        if mode == '3':
            print_separator("第二部分: 天眼查手动操作指引")
            print("本环节需要您手动操作浏览器完成数据获取：\n")
            print("  步骤 1: 访问批量查询页面 -> https://www.tianyancha.com/usercenter/report")
            print("  步骤 2: 点击上传，选择本项目 'data/export/' 目录下的文件")
            print("  步骤 3: 将生成的报告(ZIP或Excel格式)下载放入本项目的 'data/downloads/' 目录中\n")
            print("✓ 完成下载后，请重新运行程序并选择模式 5 执行最后一步。")

        # ---------------------------------------------------------
        # 第三部分：下载报告解析与入库 (手动兜底模式下)
        # ---------------------------------------------------------
        if mode == '5':
            print_separator("第三部分: 报告解析与数据入库")
            report_processor = TianyanchaReportProcessor(
                download_dir="data/downloads",
                backup_dir="data/backup/processed",
                retention_days=BACKUP_RETENTION_DAYS,
            )

            print("1. 正在扫描 data/downloads/ 目录下的文件进行基础解析...")
            df = report_processor.process_all_files()

            if not df.empty:
                print(f"\n2. 共解析出 {len(df)} 条原始企业信息，准备进行极速 Upsert 入库...")
                stats = db.upsert_company_info(df, TABLE_COMPANY_INFO)
                print("\n📊 天眼查手工数据入库统计:")
                print(f"   - 全新插入记录: {stats.get('inserted', 0)}")
                print(f"   - 匹配更新记录: {stats.get('updated', 0)}")
                print(f"   - 缺失关键字段跳过: {stats.get('skipped', 0)}")
            else:
                print("提示: data/downloads/ 目录无新数据，直接跳过解析步骤。")

            report_processor.cleanup_old_backups()
            print("✓ 第三部分完成！如需诊断，请单独选择模式 6 或 7。")

        # ---------------------------------------------------------
        # 第四部分：按最新规则全量重跑行业诊断
        # ---------------------------------------------------------
        if mode == '6':
            print_separator("第四部分: 重算当前有效企业行业诊断")
            print("此操作会按最新匹配规则逐条覆盖重算当前有效企业的诊断结果。")
            print("不会预先清空旧诊断结果；中途取消时，未处理企业会保留原诊断结果。")
            ans = ask_yes_no("确认重算当前有效企业行业诊断？(y/n): ")
            if ans == 'y':
                print("✓ 开始按最新规则逐条覆盖重算...")
                pipeline = DiagnosisPipeline()
                pipeline.run(db, TABLE_COMPANY_INFO, force_recompute=True)
                print("✓ 当前有效企业行业诊断重算完成！")
            else:
                print("已取消全量重跑。")

        # ---------------------------------------------------------
        # 第五部分：继续未完成行业诊断
        # ---------------------------------------------------------
        if mode == '7':
            print_separator("第五部分: 继续未完成行业诊断")
            print("本模式不会清空任何旧结果，只会继续处理尚未完成诊断的企业。")
            pipeline = DiagnosisPipeline()
            if pipeline.has_full_recompute_checkpoint(TABLE_COMPANY_INFO):
                ans = ask_yes_no("检测到未完成的全量覆盖重算断点，是否优先继续该全量任务？(y/n): ")
                pipeline.run(db, TABLE_COMPANY_INFO, force_recompute=(ans == 'y'))
            else:
                pipeline.run(db, TABLE_COMPANY_INFO)
            print("✓ 未完成行业诊断续跑完成！")

        # ---------------------------------------------------------
        # 第六部分：Excel 诊断报告导出
        # ---------------------------------------------------------
        if mode == '8':
            print_separator("第四部分: Excel 诊断报告导出")
            report_path = DiagnosisExporter().export_from_db(
                db,
                TABLE_COMPANY_INFO,
                TABLE_COMMERCIAL_USERS,
            )
            print(f"✓ Excel 诊断报告已生成: {report_path}")

        # ---------------------------------------------------------
        # 第七部分：自动转换导入文件格式
        # ---------------------------------------------------------
        if mode == '9':
            from src.data_transformer import DataTransformer
            print_separator("第七部分: 自动转换导入文件格式")
            
            BASE_DIR = Path(__file__).resolve().parent
            data_dir = BASE_DIR / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            
            print(f"📂 请将需要转换的文件放在 {data_dir} 目录下")
            user_input = input("请输入需要转换的文件名 (带后缀，如 custom_data.xlsx): ").strip()
            
            if user_input:
                if os.path.isabs(user_input) or "/" in user_input or "\\" in user_input:
                    input_file = Path(user_input)
                else:
                    input_file = data_dir / user_input
                    
                if input_file.exists():
                    try:
                        transformer = DataTransformer()
                        output_file = transformer.transform_file(str(input_file))
                        print(f"✓ 转换成功！新文件已保存至: {output_file}")
                        print(f"提示: 现在您可以选择模式 1 或 2，并输入此新文件名进行导入。")
                    except Exception as e:
                        print(f"❌ 转换过程中发生错误: {e}")
                else:
                    print(f"❌ 未找到文件: {input_file}")
            else:
                print("❌ 未输入文件名，操作已取消。")

        if mode == '1' and run_api:
            print_separator("🎉 完整流水线执行完毕！")

    finally:
        db.disconnect()


if __name__ == "__main__":
    main()
