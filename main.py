#!/usr/bin/env python3
import sys
import time
from pathlib import Path
from config.database import *
from src.db_manager import DatabaseManager
from src.data_exporter import DataExporter
from src.tianyancha_processor import TianyanchaProcessor
from utils.logger import setup_logger

def print_separator(title):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)

def main():
    db = DatabaseManager(DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME)
    try:
        db.create_database_if_not_exists()
        db.connect()
        db.create_commercial_users_table(TABLE_COMMERCIAL_USERS)
        db.create_company_info_table(TABLE_COMPANY_INFO)

        print("\n企业数据处理流水线启动")
        print("请选择运行模式:")
        print("  1. 完整流程 (第一、二、三部分连续执行)")
        print("  2. 仅第一部分 (导入数据 -> 提取名称 -> 生成上传批次)")
        print("  3. 仅第二部分 (提示天眼查手动操作流程)")
        print("  4. 仅第三部分 (解析下载报告 -> 自动去重入库)")
        mode = input("\n输入选项(1/2/3/4): ").strip()

        # ---------------------------------------------------------
        # 第一部分：导入 -> 去重 -> 提取 -> 拆分打包
        # ---------------------------------------------------------
        if mode in ['1', '2']:
            print_separator("第一部分: 数据入库与拆分打包")

            default_path = Path("data/import_data.xlsx")
            default_path.parent.mkdir(parents=True, exist_ok=True)

            if default_path.exists():
                print(f"✓ 自动读取默认文件: {default_path}")
                excel_file = str(default_path)
            else:
                print(f"提示: 未找到默认文件 {default_path}")
                excel_file = input("请输入源数据 Excel 的完整路径 (直接回车跳过导入步骤): ").strip()

            if excel_file: 
                print("\n[1/3] 正在导入源数据到 PostgreSQL (自动去重)...")
                stats = db.import_excel_to_db(excel_file, TABLE_COMMERCIAL_USERS)

                if isinstance(stats, dict):
                    print("\n📊 入库统计报告:")
                    print(f"  - 读取总行数: {stats.get('total', 0)}")
                    print(f"  - 去重后行数: {stats.get('unique', 0)}")
                    print(f"  - 实际新插入: {stats.get('inserted', 0)}")
                    print(f"  - 覆盖旧数据: {stats.get('updated', 0)}")
                    if stats.get('error', 0) > 0:
                        print(f"  - ❌ 错误跳过: {stats.get('error', 0)} (详情请查看 logs/)")

            print("\n[2/3] 从数据库中提取纯企业名称...")
            enterprises = db.extract_enterprise_names(TABLE_COMMERCIAL_USERS)
            print(f"✓ 成功识别并提取企业名称: {len(enterprises)} 家")

            print("\n[3/3] 正在按每批 5000 条打包成上传专用 Excel...")
            file_paths = DataExporter().export_to_excel_batches(enterprises)
            print(f"✓ 第一部分完成！共生成 {len(file_paths)} 个文件，已保存在 'data/export' 目录。")

        # ---------------------------------------------------------
        # 第二部分：人工干预提示 (天眼查操作)
        # ---------------------------------------------------------
        if mode in ['1', '3']:
            print_separator("第二部分: 天眼查手动操作指引")
            print("本环节需要您手动操作浏览器完成数据获取：\n")
            print("  步骤 1: 打开浏览器并登录天眼查")
            print("  步骤 2: 访问批量查询页面 -> https://www.tianyancha.com/usercenter/report")
            print("  步骤 3: 点击上传，选择本项目 '企业数据/' 目录下的刚刚生成的批次 Excel 文件")
            print("  步骤 4: 等待天眼查生成报告")
            print("  步骤 5: 将生成的报告(ZIP或Excel格式)下载并放入本项目的 'data/data/downloads/' 目录中\n")

            if mode == '1':
                input(">>> 请按照上述步骤完成操作，把文件放进 data/downloads/ 后，按回车键继续第三部分...")
            else:
                print("✓ 指引结束。完成下载后，请重新运行程序并选择模式 4 执行最后一步。")

        # ---------------------------------------------------------
        # 第三部分：下载报告解析与入库
        # ---------------------------------------------------------
        if mode in ['1', '4']:
            print_separator("第三部分: 报告解析与数据入库")
            print("正在扫描 data/downloads/ 目录下的文件...")

            processor = TianyanchaProcessor(retention_days=BACKUP_RETENTION_DAYS)
            df = processor.process_all_files()

            if not df.empty: 
                print(f"\n共解析出 {len(df)} 条企业信息，准备进行智能双主键 Upsert 入库...")
                stats = db.upsert_company_info(df, TABLE_COMPANY_INFO)
                print("\n📊 天眼查数据入库统计:")
                print(f"  - 全新插入记录: {stats.get('inserted', 0)}")
                print(f"  - 匹配更新记录: {stats.get('updated', 0)}")
                print(f"  - 缺失关键字段跳过: {stats.get('skipped', 0)}")
                if stats.get('errors', 0) > 0:
                    print(f"  - ❌ 执行异常错误: {stats.get('errors', 0)} (详情请查看 logs/)")
            else:
                print("提示: 在 data/downloads/ 目录中未找到任何有效的数据，已跳过入库环节。")

            processor.cleanup_old_backups()
            print("✓ 第三部分完成！处理过的报告已移动至 data/backup/processed/ 备份目录。")

        if mode == '1':
            print_separator("🎉 完整流水线执行完毕！")

    finally:
        db.disconnect()

if __name__ == "__main__": 
    main()
