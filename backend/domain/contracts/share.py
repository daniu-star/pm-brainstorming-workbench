"""contracts 子模块：会话共享、成员组、权限总览与模型配置载荷（自原 contracts.py 按行切片，勿手改结构）。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# 依赖的前序子模块（按依赖顺序再导出）
from .constants import *  # noqa: F401,F403
from .enums import *  # noqa: F401,F403

# ---- 原 contracts.py 第 1167-1283 行 ----
class SessionSharePayload(StrictModel):
    """共享会话：把「查看」或「可提交命令」角色授予另一个账号。"""

    email: str = Field(min_length=3, max_length=320)
    role: Literal["viewer", "editor"] = "viewer"


class GroupMemberPayload(StrictModel):
    """成员组里的一行：邮箱 + 角色（与单个会话共享同样的两种角色）。"""

    email: str = Field(min_length=3, max_length=320)
    role: Literal["viewer", "editor"] = "viewer"


class CreateGroupPayload(StrictModel):
    """新建成员组：名字在同一个所有者名下唯一。"""

    name: str = Field(min_length=1, max_length=80)


class MemberGroupMemberView(StrictModel):
    email: str
    role: Literal["viewer", "editor"] = "viewer"
    created_at: str = ""


class MemberGroupView(StrictModel):
    id: str
    name: str
    owner_email: str = ""
    members: list[MemberGroupMemberView] = Field(default_factory=list)
    created_at: str = ""


class MemberGroupListPage(StrictModel):
    items: list[MemberGroupView] = Field(default_factory=list)


class ApplyGroupPayload(StrictModel):
    """把某个成员组一次性应用到会话。"""

    group_id: str = Field(min_length=8, max_length=64)


class ApplyGroupReceipt(StrictModel):
    """把成员组一次性应用到某个会话：新增 / 已是成员（跳过）/ 组内总人数。"""

    group_id: str
    added: int = 0
    already_shared: int = 0
    members_total: int = 0


class AccessShareView(StrictModel):
    """统一权限页里「我共享出去」的一条成员。"""

    email: str
    role: Literal["viewer", "editor"]
    created_at: str = ""


class AccessOwnedSessionView(StrictModel):
    """我创建的会话 + 我共享给了谁（第 39 批统一权限页）。"""

    session_id: str
    title: str = ""
    phase: SessionPhase
    updated_at: str = ""
    shares: list[AccessShareView] = Field(default_factory=list)


class AccessIncomingSessionView(StrictModel):
    """别人共享给我的会话 + 我的角色（第 39 批统一权限页）。"""

    session_id: str
    title: str = ""
    phase: SessionPhase
    owner_email: str
    role: Literal["viewer", "editor"]
    updated_at: str = ""


class AccessOverviewTotals(StrictModel):
    owned: int = 0
    shared_out: int = 0
    incoming: int = 0
    groups: int = 0


class AccessOverview(StrictModel):
    """``GET /api/v2/access``：我的 / 共享出去的 / 共享给我的 / 成员组。"""

    owned: list[AccessOwnedSessionView] = Field(default_factory=list)
    incoming: list[AccessIncomingSessionView] = Field(default_factory=list)
    groups: list[MemberGroupView] = Field(default_factory=list)
    totals: AccessOverviewTotals = Field(default_factory=AccessOverviewTotals)


class LlmConfigPayload(StrictModel):
    """用户提交自己的模型 API 配置（BYOK）。

    只要 base_url 指向 OpenAI 兼容接口即可（DeepSeek、OpenAI、各类中转站均可）。
    api_key 落库前用 ``core.crypto`` 加密，接口永远只回显末 4 位。
    """

    base_url: str = Field(min_length=8, max_length=512)
    model: str = Field(min_length=1, max_length=128)
    api_key: str = Field(min_length=8, max_length=512)
    disable_reasoning: bool = True

    @field_validator("base_url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        text = value.strip().rstrip("/")
        if not (text.startswith("http://") or text.startswith("https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return text

class LoginAccountCreatePayload(StrictModel):
    """站长开通成员账号：邮箱 + 初始密码（至少 8 位）。"""

    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=40)

    @field_validator("email")
    @classmethod
    def _email_shape(cls, value: str) -> str:
        text = value.strip()
        if "@" not in text or "." not in text.split("@")[-1]:
            raise ValueError("邮箱格式不正确")
        return text


class LoginAccountUpdatePayload(StrictModel):
    """站长改成员账号：改密码或停用/启用，二选一。"""

    password: str | None = Field(default=None, min_length=8, max_length=128)
    disabled: bool | None = None

