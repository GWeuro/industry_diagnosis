"""数据库连接管理与共享工具。"""
import re
import psycopg2
from psycopg2 import sql
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
from functools import wraps
from utils.logger import setup_logger

logger = setup_logger("db_manager")


def normalize_diagnosis_scenario(value):
    compact = re.sub(r"\s+", "", str(value or "").strip())
    if re.fullmatch(r"场景[1-9]", compact):
        return compact
    if compact == "临时Mock":
        return compact
    return ""


def with_reconnect(func):
    """
    数据库连接重连装饰器。
    在执行方法前检查连接，如果执行中发生连接类异常，则尝试重连并重试一次。
    """
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            # 执行前先检查一次连接
            self.ensure_connection()
            return func(self, *args, **kwargs)
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
            logger.warning(f"检测到数据库连接异常 ({e})，尝试重连并重试 {func.__name__}...")
            # 强制重连
            self.ensure_connection(force_reconnect=True)
            # 重试执行
            return func(self, *args, **kwargs)
    return wrapper


class ConnectionMixin:
    """数据库连接管理 Mixin。"""

    def __init__(self, host, port, user, password, database):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database
        self.conn = None
        self.cursor = None

    def create_database_if_not_exists(self):
        try:
            conn = psycopg2.connect(host=self.host, port=self.port, user=self.user,
                                    password=self.password, database='postgres')
            conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (self.database,))
            if not cursor.fetchone():
                cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database)))
                logger.info(f"✓ 数据库 '{self.database}' 创建成功")
            cursor.close()
            conn.close()
        except Exception as e:
            logger.error(f"✗ 创建数据库失败: {e}")
            raise

    def connect(self):
        self.conn = psycopg2.connect(host=self.host, port=self.port, user=self.user,
                                     password=self.password, database=self.database)
        self.cursor = self.conn.cursor()

    def ensure_connection(self, force_reconnect=False):
        """确保数据库连接可用。如果连接断开，自动重连。"""
        if force_reconnect or self.conn is None or self.conn.closed != 0:
            if self.conn:
                logger.info("数据库连接已关闭或需要强制重连，正在重新连接...")
            try:
                self.disconnect()
            except:
                pass
            self.connect()
            return

        # 即使连接没关闭，也通过简单查询确认服务端没断开
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT 1")
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            logger.info("数据库连接失效，正在尝试重新连接...")
            self.connect()

    def disconnect(self):
        if self.cursor:
            try:
                self.cursor.close()
            except:
                pass
        if self.conn:
            try:
                self.conn.close()
            except:
                pass

    def _safe_rollback(self):
        """安全回滚事务，防止连接已关闭时 rollback 报错"""
        try:
            if self.conn and not self.conn.closed:
                self.conn.rollback()
        except:
            pass
