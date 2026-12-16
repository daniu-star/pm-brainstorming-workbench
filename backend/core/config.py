import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 始终从 backend/.env 加载，避免启动目录不同导致配置静默丢失。
# load_dotenv 同时写入 os.environ，保证 os.getenv 直接读取的模块行为不变。
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(dotenv_path=ENV_FILE)

_DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
]

# 生产站点（同源反代后其实用不到 CORS，但保留白名单以免哪天需要直连）。
_KNOWN_PRODUCTION_ORIGINS = ["https://www.brainstorming.top", "https://brainstorming.top"]

_WILDCARD_ORIGIN = "*"


def _parse_cors_origins(raw: str | None) -> list[str]:
    """解析逗号分隔的允许来源，并**丢弃通配符**。

    通配符 ``*`` 与 ``allow_credentials=True`` 组合时，Starlette 会把请求的
    ``Origin`` 原样回显、再带 ``Access-Control-Allow-Credentials: true``——
    等于允许任意站点携带会话 Cookie 读接口（线上评测记录 D=85 的单点绕过）。
    这里直接拒绝通配符：要么给具体域名，要么就靠同源反代（推荐）。
    """

    if not raw:
        return list(_DEFAULT_CORS_ORIGINS)

    parsed: list[str] = []
    for origin in (item.strip() for item in raw.split(",")):
        if not origin:
            continue
        if origin == _WILDCARD_ORIGIN:
            import logging

            logging.getLogger(__name__).warning(
                "event=cors.wildcard_origin_ignored hint=拒绝通配符来源（与 allow_credentials 组合等于放开任意站点），"
                "请改成具体域名或走同源反代"
            )
            continue
        parsed.append(origin)

    # 配置里只写了通配符时回落到默认本地白名单 + 已知生产域，避免变成「空白名单」后
    # 本地开发也全被浏览器拦掉。
    if not parsed:
        return [*_DEFAULT_CORS_ORIGINS, *_KNOWN_PRODUCTION_ORIGINS]
    return parsed


class Settings(BaseSettings):
    """全局配置：字段名小写、环境变量大写，pydantic-settings 自动匹配。

    注意：cors_origins 是逗号分隔的环境变量（非 JSON），
    pydantic-settings 对 list 字段默认按 JSON 解析会报错，
    因此该字段通过 validation_alias 屏蔽自动解析，
    由 default_factory 沿用 os.getenv 语义（OS 环境变量优先于 .env）。
    """

    model_config = SettingsConfigDict(env_file=str(ENV_FILE), extra="ignore")

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o"
    #: 兜底模型（第 154 批修 C1）：默认给可用值，不再留空。
    #: 全部动作默认用 ``llm_model``（快模型）；某一步可重试失败后，runner 把这一 Run 的
    #: 客户端模型切到兜底模型再重试一次，用「慢一点但更强」换成功率，而不是一开始就用贵模型。
    #: 默认值对应 .env 当前部署（deepseek-flash → deepseek-v4-pro，与设计评审 v10 记录一致）；
    #: 换供应商/模型时同步改 LLM_FALLBACK_MODEL。BYOK 下只要用户 Key 与平台同供应商
    #: （base_url 一致）同样会切，且只借用这一次重试，之后立即切回原模型。留空 = 显式关闭兜底。
    llm_fallback_model: str = "deepseek-v4-pro"
    llm_embedding_model: str = "text-embedding-3-small"
    #: 单次上游请求的硬超时（秒）。工作流传入的 timeout 是「整个步骤」的上限，
    #: 每次请求实际超时取二者较小值（见 core.llm_client.LLMClient.complete）。
    llm_timeout_seconds: float = 60.0
    #: 步骤级显式重试次数（第 154 批修 P1「死配置」）：由执行器统一控制并计数，
    #: SDK 内部重试恒为 0（PRD FR-08 禁止隐藏重试）。单步骤最多 ``1 + llm_max_retries``
    #: 次上游尝试；默认 1 = 首次 + 1 次重试 = 2 次尝试，与 MAX_STEP_ATTEMPTS=2、
    #: MAX_UPSTREAM_CALLS_PER_RUN=32（8 席 × 2 次尝试 × 2 次步骤尝试）对齐。
    #: 调大它意味着单步骤可能更多次重试：预算闸门照常按实际上游调用计数，超限会显式
    #: 失败（BUDGET_EXCEEDED），不会静默烧预算。
    llm_max_retries: int = 1
    # FR-08 预算档位：standard|lean|frugal，只收紧不放宽（见 domain.contracts.BUDGET_PROFILES）
    llm_budget_profile: str = "standard"
    #: BYOK 模式：``byok``（默认）要求每个账户自带模型 Key；``system`` 用 .env 共享 Key
    #: （仅本地联调/内部测试使用，线上部署应保持 byok）。
    llm_key_mode: str = "byok"
    # 推理型模型（deepseek-flash/reasoner 等）会把 completion 预算先花在 reasoning_content 上，
    # 导致结构化输出的 content 为空。默认关闭思考（LLM_DISABLE_REASONING=false 可恢复）。
    llm_disable_reasoning: bool = True

    # 账户级配额（滚动 24 小时）：同一 owner 的累计模型消耗上限，0 表示不限。
    # 与单 Run 预算互补：单 Run 预算防一次性烧太多，账户配额防一个账号反复烧。
    # 第 154 批修 F8：默认不再关闭（0）。实测单轮八席约 5.5 万 token / 16 次调用；在途 Run
    # 按预算上限预占（7.4 万 token / 32 次调用），单账号最多 3 排队 + 2 运行 = 5 个在途
    # （≤37 万 token / 160 次调用）。默认值给「一天约 18 轮脑暴」的余量：新账号首轮不会被拦，
    # 陌生账号也不能无限烧；需要放开时设 0，需要收紧时调小。
    account_daily_token_limit: int = 1_000_000
    account_daily_call_limit: int = 200

    stt_api_key: str = ""
    stt_base_url: str = "https://api.openai.com/v1"
    stt_model: str = "whisper-1"
    stt_language: str = "zh"
    stt_timeout_seconds: float = 45.0
    stt_max_audio_bytes: int = 12 * 1024 * 1024
    stt_max_recording_seconds: int = 300

    tts_timeout_seconds: float = 30.0
    tts_max_characters: int = 3000

    backend_port: int = 8000
    backend_host: str = "0.0.0.0"
    cors_origins: list[str] = Field(
        default_factory=lambda: _parse_cors_origins(os.getenv("CORS_ORIGINS")),
        validation_alias="_cors_origins_do_not_read_from_env",
    )

    smtp_host: str = "smtp.163.com"
    smtp_port: int = 465
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = Field(default="", validation_alias=AliasChoices("SMTP_FROM", "SMTP_FROM_EMAIL"))
    smtp_use_ssl: bool = True
    smtp_timeout_seconds: float = 20.0
    # 邮件 HTTP 代理（第 40 批）：部分容器平台会封掉出站 25/465/587，
    # 直连 SMTP 会超时；配置代理后改为 POST 到该地址由外部转发，失败再回落直连。
    # 别名兼容：Space/部署平台上的 Secret 名可能带 VERCEL_ 前缀
    # （历史上的 email_service.py 直接读 VERCEL_EMAIL_PROXY_URL），
    # 两种写法都必须认，否则代理永远配不上、验证码只能落日志。
    email_proxy_url: str = Field(
        default="",
        validation_alias=AliasChoices("EMAIL_PROXY_URL", "VERCEL_EMAIL_PROXY_URL"),
    )
    email_proxy_key: str = Field(
        default="",
        validation_alias=AliasChoices("EMAIL_PROXY_KEY", "VERCEL_EMAIL_PROXY_KEY"),
    )
    # 邮件兜底（第 40 批）：容器平台既封 SMTP 出站、又没有配置 HTTP 代理时，
    # 验证码发不出去会直接卡到超时，登录链路不可用。
    # 打开本开关后改为把验证码写进服务日志（只有平台所有者能看），
    # 并且接口立刻返回成功，保证「登录入口可用 + 运营可人工转达」。
    # 只建议自建/私有部署开启；公开站点请改配 EMAIL_PROXY_URL 或可用 SMTP。
    auth_code_log_fallback: bool = False
    # 第 67 批补充：登录邮件通道的**真实**状态。留空时由「最近一次真实投递结果」推断，
    # 避免「SMTP 配了但平台封端口」时 methods 一直报可用、登录页不切密码登录。
    # 取值："" (自动) / email / logs / unavailable
    auth_email_channel: str = ""

    # V3 用 JWT_SECRET 签发登录 Cookie，V4 改名为 AUTH_SECRET_KEY。
    # 线上 Space 里可能只配了旧名字，这里做兼容回退，避免升级后登录直接 500。
    auth_secret_key: str = Field(default="", validation_alias=AliasChoices("AUTH_SECRET_KEY", "JWT_SECRET"))
    # 公开报告链接的独立签名密钥（域分离）：不配则回退 AUTH_SECRET_KEY；
    # 两者都缺或不足 32 字符时 public_reports 直接拒绝签发/校验（fail-closed，不再有内置兜底串）。
    public_report_secret: str = Field(
        default="", validation_alias=AliasChoices("PUBLIC_REPORT_SECRET", "REPORT_LINK_SECRET")
    )
    auth_cookie_name: str = "pm_brainstorm_session"
    auth_cookie_secure: bool = False
    auth_cookie_samesite: str = "lax"
    auth_cookie_domain: str = ""
    auth_session_days: int = 7
    # 管理员密码登录（第 67 批）：Hugging Face 等容器平台封掉出站 SMTP 后，
    # 验证码只能写进服务日志，登录体感极差。配置密码后可在登录页直接进入，
    # 完全不依赖邮件通道。
    # - ``AUTH_PASSWORD_EMAIL``：允许密码登录的邮箱（逗号分隔多个）。为空则禁用。
    # - ``AUTH_PASSWORD_HASH``：PBKDF2 哈希（优先），格式见 core/auth.hash_password。
    # - ``AUTH_PASSWORD``：明文兜底（仅方便快速自建；生产建议用哈希）。
    auth_password_email: str = ""
    auth_password_hash: str = ""
    auth_password: str = ""
    auth_code_expire_minutes: int = 10
    auth_code_resend_seconds: int = 60

    chroma_persist_dir: str = "./data/chroma_db"
    session_data_dir: str = "./data/sessions"

    # 四角色并发脑暴之间的间隔（秒），默认 0 表示不等待（B080）。
    agent_role_interval: float = 0.0

    # Loop Studio 真实执行沙箱：把「开发/测试」阶段的产物真正跑起来。
    # 默认关闭；`loop_sandbox_allowed_commands` 为空时即使 enabled 也不会执行（fail-closed）。
    # 说明：这是**进程级隔离**（独立临时目录、最小环境变量、超时、输出截断），
    # 不是安全边界——只在本地/受信环境开启，不要对外暴露给不可信用户。
    loop_sandbox_enabled: bool = False
    #: 逗号分隔的可执行文件名白名单（例如 ``python,node``）；只匹配 basename。
    loop_sandbox_allowed_commands: str = ""
    loop_sandbox_timeout_seconds: int = 20
    loop_sandbox_max_output_bytes: int = 8192
    #: 沙箱工作目录的父目录；空 → 系统临时目录（每次运行建独立子目录并清理）。
    loop_sandbox_workdir: str = ""

    # 匿名诊断视图（第 58 批）的开关（第 61 批）：``/health/detail`` 默认允许匿名
    # 读脱敏子集，方便 Uptime Kuma 之类的第三方探活看到 Worker 心跳/持久化状态。
    # 但队列深度、库大小也属于部署内部信息——不想对外暴露的部署可以置
    # ``HEALTH_DETAIL_ANONYMOUS=false``，此后匿名请求得到 401，只留 ``/health``
    # 与 ``/health/ready`` 两个「能跑吗」级别的探活端点。
    health_detail_anonymous: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value):
        """允许构造时传入逗号分隔字符串。"""
        if isinstance(value, str):
            return _parse_cors_origins(value)
        return value


settings = Settings()
