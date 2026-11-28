"""会话仓储共享常量与内部工具（由 session_repo 拆出）。

含分页上下限、``UNSET`` 哨兵、成员角色常量与工具函数；只依赖 domain.contracts，
不被任何会话簇反向依赖。
"""

from __future__ import annotations

from domain.contracts import MessageStatus


#: 区分「字段不改」与「字段置 None」。
UNSET: Any = object()

MAX_MESSAGES_PAGE = 100
MIN_MESSAGES_PAGE = 1

#: 未完成的消息（流式占位）；软删会话时统一标记为 interrupted。
ACTIVE_MESSAGE_STATUSES = (MessageStatus.draft.value,)


# --------------------------------------------------------------------------- #
# 内部工具
# --------------------------------------------------------------------------- #


def _value(item: Any) -> Any:
    """枚举取 value，其他原样返回。"""

    return getattr(item, "value", item)


def _page_limit(limit: int | None, *, default: int = 50) -> int:
    if limit is None:
        limit = default
    return max(MIN_MESSAGES_PAGE, min(int(limit), MAX_MESSAGES_PAGE))



SESSION_ROLE_OWNER = "owner"
SESSION_ROLE_EDITOR = "editor"
SESSION_ROLE_VIEWER = "viewer"
SESSION_SHARE_ROLES = (SESSION_ROLE_VIEWER, SESSION_ROLE_EDITOR)
SESSION_ROLE_RANK = {
    SESSION_ROLE_VIEWER: 1,
    SESSION_ROLE_EDITOR: 2,
    SESSION_ROLE_OWNER: 3,
}



#: 内容清除时给证据标题用的墓碑文案（保留行以便审计追溯，不回填正文）。
PURGED_TITLE = "（已删除）"
