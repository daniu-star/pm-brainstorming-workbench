"""contracts 子模块：常量与限额 + 基础工具（new_id/canonical_json/StrictModel）（自原 contracts.py 按行切片，勿手改结构）。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ---- 原 contracts.py 第 27-226 行 ----
SCHEMA_VERSION = 1

MAX_USER_INPUT_CHARS = 8000
MAX_CONTEXT_INPUT_TOKENS = 12_000
MAX_OUTPUT_TOKENS = 1_500
MAX_SYNTHESIS_OUTPUT_TOKENS = 2_200
MAX_RUN_INPUT_TOKENS = 60_000
MAX_RUN_OUTPUT_TOKENS = 14_000
# 8 位专家各一次 + 合成 + 修复重试余量；四角色时代是 10，扩到八角色后必须同步抬升。
MAX_UPSTREAM_CALLS_PER_RUN = 14
def _env_positive_int(name: str, default: int) -> int:
    """允许用环境变量覆盖超时：慢供应商（网关/代理）单步可能超过 90 秒。"""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


STEP_TIMEOUT_SECONDS = _env_positive_int("STEP_TIMEOUT_SECONDS", 90)
RUN_TIMEOUT_SECONDS = _env_positive_int("RUN_TIMEOUT_SECONDS", 300)
ROLE_PARALLELISM = 4
MAX_RUNNING_RUNS = 2
MAX_QUEUED_RUNS_PER_USER = 3
COMMANDS_PER_MINUTE = 20
MAX_REVISION_ROUNDS = 1
LEASE_SECONDS = 30
LEASE_RENEW_SECONDS = 10
QUEUE_WAIT_LIMIT_SECONDS = 600
# FR-06 事件保留：未压缩事件保留 7 天；活动 Run 不压缩；压缩后保留每个 Run 的终结事件。
EVENT_RETENTION_DAYS = 7
EVENT_COMPACT_INTERVAL_SECONDS = 3600

#: 幂等记录保留天数（PRD §5.3 原写 30 天；这里按「可重放窗口」收紧到 7 天，
#: 因为客户端只会在秒级窗口内重试同一 request_id，7 天足以覆盖跨天故障排查）。
IDEMPOTENCY_RETENTION_DAYS = 7
#: 维护性清理（幂等记录 / 过期验证码）的触发间隔，默认 6 小时。
MAINTENANCE_INTERVAL_SECONDS = 6 * 3600
#: 中间载荷（步骤上下文快照 / 角色结果 JSON / 候选表）保留天数，默认 90 天；``0`` 表示关闭。
#: 这些数据只服务于「重试复用」与故障排查，不属于用户可见记录；长期保留会让库随任务量
#: 线性增长（一次四角色头脑风暴就有 4-8 条上下文快照 + 候选 JSON）。
LLM_PAYLOAD_RETENTION_DAYS = 90
#: 账户级配额窗口：同一 owner 在滚动窗口内的模型消耗上限（token / 上游调用次数）。
#: 与单 Run 预算互补——单 Run 预算防「一次任务烧太多」，账户配额防「一个账号反复烧」。
#: 具体数值来自 ``ACCOUNT_DAILY_TOKEN_LIMIT`` / ``ACCOUNT_DAILY_CALL_LIMIT``，0 表示不限。
ACCOUNT_QUOTA_WINDOW_SECONDS = 24 * 3600

# BYOK（账户自带模型）：平台前期免费，模型调用由用户自己买单。这两个默认值只用于
# 前端表单预填与提示，不参与服务端调用——真正生效的是用户在「模型 API 设置」里保存的值。
LLM_CONFIG_DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
LLM_CONFIG_DEFAULT_MODEL = "deepseek-flash"

# FR-08 预算档位：只允许在默认限额基础上**收紧**，用于低成本环境（如个人额度）。
# 通过环境变量 LLM_BUDGET_PROFILE=standard|lean|frugal 选择，写入 Run.budget_json 后可复现。
BUDGET_PROFILE_STANDARD = "standard"
BUDGET_PROFILES: dict[str, dict[str, int]] = {
    BUDGET_PROFILE_STANDARD: {},
    "lean": {
        "max_run_input_tokens": 24_000,
        "max_run_output_tokens": 6_000,
        "max_upstream_calls": 6,
        "max_context_input_tokens": 6_000,
        "max_output_tokens": 900,
        "max_step_output_tokens": 900,
        "max_synthesis_output_tokens": 1_200,
    },
    "frugal": {
        "max_run_input_tokens": 12_000,
        "max_run_output_tokens": 3_000,
        "max_upstream_calls": 4,
        "max_context_input_tokens": 4_000,
        "max_output_tokens": 700,
        "max_step_output_tokens": 700,
        "max_synthesis_output_tokens": 900,
    },
}
BUDGET_PROFILE_NAMES = tuple(BUDGET_PROFILES)


def budget_profile_limits(profile: str | None) -> dict[str, int]:
    """返回档位覆盖值；未知/空档位按 standard（不覆盖）。"""

    name = (profile or "").strip().lower() or BUDGET_PROFILE_STANDARD
    return dict(BUDGET_PROFILES.get(name) or {})

# FR-04C 结构上限
MAX_DISPLAY_TEXT_CHARS = 6_000
MAX_CLAIMS_PER_ROLE_RESULT = 12
MAX_CLAIM_TEXT_CHARS = 500
MAX_OPTIONS_PER_ROLE_RESULT = 3
MAX_CRITICAL_ISSUES = 4
MAX_EXPERIMENTS_PER_ROLE_RESULT = 3
MAX_REFS_PER_ITEM = 8
MAX_LOCAL_ID_CHARS = 64
MAX_EVIDENCE_EXCERPT_CHARS = 8000

# 分页（FR-02）
MESSAGES_PAGE_DEFAULT = 50
MESSAGES_PAGE_MAX = 100
SESSIONS_PAGE_DEFAULT = 20
SESSIONS_PAGE_MAX = 100

# 审计（FR-07）
# 目标 6 问 = 六个维度各至少一问；用户可随时收尾，但报告至少需要 3 个已答问题才有判定基础。
AUDIT_QUESTION_TARGET = 6
AUDIT_QUESTION_HARD_LIMIT = 12
AUDIT_MIN_ANSWERED_FOR_REPORT = 3
AUDIT_DIMENSIONS: tuple[str, ...] = (
    "problem_validity",
    "solution_effectiveness",
    "technical_risk",
    "business_loop",
    "user_adoption",
    "execution_risk",
)
AUDIT_DIMENSION_LABELS: dict[str, str] = {
    "problem_validity": "问题真实性",
    "solution_effectiveness": "方案有效性",
    "technical_risk": "技术风险",
    "business_loop": "商业闭环",
    "user_adoption": "用户采用",
    "execution_risk": "执行风险",
}

# 专家角色（v1 的 user 映射为 target_user）
EXPERT_ROLES: tuple[str, ...] = ("cto", "designer", "ops", "target_user")
ROLE_ORDER: dict[str, int] = {r: i for i, r in enumerate(EXPERT_ROLES)}
ALL_ROLE_CODES: tuple[str, ...] = (
    "coach",
    "cto",
    "designer",
    "ops",
    "target_user",
    "moderator",
    "interviewer",
)

SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")
PROMPT_VERSION_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #


def new_id() -> str:
    """32 位小写十六进制 ID（与既有 session_id 兼容）。"""
    return uuid.uuid4().hex


def new_request_id() -> str:
    """客户端 request_id 的默认形态：标准 UUID 字符串。"""
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_session_id(value: str) -> bool:
    return bool(value) and bool(SESSION_ID_RE.match(value))


def canonical_json(payload: Any) -> str:
    """稳定序列化：用于输入哈希与幂等键比较。"""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def input_hash(action: str, resource_scope: str, payload: Any, expected_version: int | None) -> str:
    """幂等输入哈希：资源身份 + action + payload + expected_version。

    不含连接时间等传输噪声（PRD §5.3）。
    """
    return sha256_text(
        canonical_json(
            {
                "action": action,
                "resource_scope": resource_scope,
                "payload": payload,
                "expected_session_version": expected_version,
            }
        )
    )


class StrictModel(BaseModel):
    """所有契约的基础类：拒绝额外字段。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
