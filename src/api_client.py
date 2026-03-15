"""天眼查 API 客户端模块"""
import os
import requests
import pandas as pd
import time
import shutil
from pathlib import Path
from dotenv import load_dotenv
from utils.logger import setup_logger

load_dotenv()
logger = setup_logger("api_client")


class TianyanchaAPIClient:
    def __init__(self, token=None):
        self.token = token or os.getenv("TIANYANCHA_API_TOKEN")
        # ✅ 修复：协议 http→https，接口路径 baseinfo/2.0→baseinfo/normal
        self.base_url = "https://open.api.tianyancha.com/services/open/ic/baseinfo/normal"
        self.headers = {"Authorization": self.token}

    def _format_time(self, ts):
        if not ts or str(ts) == 'None':
            return None
        try:
            return time.strftime("%Y-%m-%d", time.localtime(int(ts) / 1000))
        except:
            return str(ts)

    def get_base_info(self, keyword):
        if not self.token:
            logger.error("未配置 TIANYANCHA_API_TOKEN")
            return {"error": "未在 .env 中找到 API Token，请先配置！"}

        params = {"keyword": keyword}
        try:
            res = requests.get(self.base_url, params=params, headers=self.headers, timeout=15)
            if res.status_code != 200:
                logger.error(f"API 请求失败 HTTP {res.status_code} - {res.text}")
                return {"error": f"HTTP {res.status_code}"}

            data = res.json()
            error_code = data.get("error_code", -1)

            if error_code == 0:
                return {"success": True, "data": data.get("result", {})}
            elif error_code == 300000:
                return {"success": True, "data": None, "reason": "未匹配到相关企业"}
            else:
                reason = data.get("reason", "未知错误")
                logger.error(f"API 业务报错 [{error_code}]: {reason}")
                return {"error": f"账户异常或接口报错 ({error_code}: {reason})"}

        except requests.exceptions.RequestException as e:
            logger.error(f"API 网络请求异常: {e}")
            return {"error": f"网络异常: {str(e)}"}

    def parse_api_result(self, keyword, result):
        if not result:
            return {
                "原文件导入名称": keyword,
                "系统匹配企业名称": "未匹配到相关企业",
                "统一社会信用代码": "-",
            }

        industry_all = result.get("industryAll") or {}
        return {
            "原文件导入名称": keyword,
            "系统匹配企业名称": result.get("name"),
            "登记状态": result.get("regStatus"),
            "统一社会信用代码": result.get("creditCode"),
            "法定代表人": result.get("legalPersonName"),
            "成立日期": self._format_time(result.get("estiblishTime")),
            "核准日期": self._format_time(result.get("approvedTime")),
            "注册资本": result.get("regCapital"),
            "实缴资本": result.get("actualCapital"),
            "电话": result.get("phoneNumber"),
            "邮箱": result.get("email"),
            "登记机关": result.get("regInstitute"),
            "企业(机构)类型": result.get("companyOrgType"),
            "纳税人识别号": result.get("taxNumber"),
            "注册号": result.get("regNumber"),
            "组织机构代码": result.get("orgNumber"),
            "营业期限": f"{self._format_time(result.get('fromTime')) or ''} 至 {self._format_time(result.get('toTime')) or '无固定期限'}",
            "国标行业门类": industry_all.get("category"),
            "国标行业大类": industry_all.get("categoryBig"),
            "国标行业中类": industry_all.get("categoryMiddle"),
            "国标行业小类": industry_all.get("categorySmall"),
            "企业规模": result.get("staffNumRange"),
            "经营范围": result.get("businessScope"),
            "企业简介": result.get("alias"),
            "所属省份": result.get("base"),
            "所属城市": result.get("city"),
            "所属区县": result.get("district"),
            "企业地址": result.get("regLocation"),
        }

    def process_enterprise_list(self, enterprises: list) -> pd.DataFrame:
        """
        ✅ 新增：直接传入企业名称列表调用 API，不依赖文件。
        用于少量企业（<100）时跳过文件生成步骤直接查询。
        返回 DataFrame，中途报错时返回已查询部分。
        """
        all_data = []
        total = len(enterprises)
        for idx, name in enumerate(enterprises, 1):
            if not name:
                continue
            print(f"   [{idx}/{total}] 正在查询 API: {name} ...", end="\r")
            res = self.get_base_info(name)
            if res.get("error"):
                print(f"\n❌ 严重错误: {res['error']}。已停止处理，本批企业未打标，可重新执行。")
                return pd.DataFrame(all_data)
            parsed = self.parse_api_result(name, res.get("data"))
            all_data.append(parsed)
            time.sleep(0.15)

        if all_data:
            print(f"\n✓ API 查询完成，共处理 {len(all_data)} 家企业。")
        return pd.DataFrame(all_data)

    def process_export_files(self, export_dir="data/export", backup_dir="data/backup/exported"):
        """读取 data/export 下的批次文件逐一调用 API，用于大批量（≥100）或模式4独立调用。"""
        export_path = Path(export_dir)
        backup_path = Path(backup_dir)
        backup_path.mkdir(parents=True, exist_ok=True)

        all_data = []
        excel_files = list(export_path.glob("*.xls")) + list(export_path.glob("*.xlsx"))
        if not excel_files:
            logger.info("没有找到待处理的批次文件")
            return pd.DataFrame()

        print(f"\n共找到 {len(excel_files)} 个待查批次文件，准备调用 API...")

        for file_path in excel_files:
            try:
                engine = 'xlrd' if file_path.suffix == '.xls' else 'openpyxl'
                df = pd.read_excel(file_path, header=None, engine=engine)
                names = df[0].dropna().astype(str).str.strip().tolist()

                print(f"-> 正在处理 {file_path.name}，包含 {len(names)} 家企业...")
                result_df = self.process_enterprise_list(names)

                if not result_df.empty:
                    all_data.append(result_df)

                # 只有整个文件全部处理完才移入备份
                valid_count = len([n for n in names if n])
                if len(result_df) == valid_count:
                    timestamp = time.strftime("%Y%m%d_%H%M%S")
                    new_name = f"{file_path.stem}_{timestamp}{file_path.suffix}"
                    shutil.move(str(file_path), str(backup_path / new_name))
                    print(f"✓ {file_path.name} 处理完成，已移入备份。")
                else:
                    print(f"⚠️  {file_path.name} 未完全处理，保留原文件供重试。")
                    return pd.concat(all_data, ignore_index=True) if all_data else pd.DataFrame()

            except Exception as e:
                logger.error(f"处理文件 {file_path} 失败: {e}")
                print(f"\n❌ 读取文件 {file_path.name} 失败: {e}")

        return pd.concat(all_data, ignore_index=True) if all_data else pd.DataFrame()
