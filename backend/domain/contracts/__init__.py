"""V4 canonical 数据契约（PRD §5 / §6）。

本模块是唯一的类型真相来源：
- API 请求/响应、持久化 JSON 列、Worker 输入输出都复用这里的模型；
- 只做类型、枚举与长度校验，不做数据库或网络访问；
- 后端 Pydantic 模型一律 ``extra="forbid"``（FR-04C），未知字段直接拒绝。

时间统一为 UTC ISO-8601 文本（``2026-11-18T03:00:00Z``）；租约与截止时间
另用 epoch 秒整数，便于在 SQL 中比较。
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# 按依赖顺序再导出全部子模块；外部沿用 `from domain.contracts import X` / `C.X`
from .constants import *  # noqa: F401,F403
from .enums import *  # noqa: F401,F403
from .models_product import *  # noqa: F401,F403
from .commands import *  # noqa: F401,F403
from .share import *  # noqa: F401,F403
from .loop import *  # noqa: F401,F403
from .views import *  # noqa: F401,F403

_SUBMODULES = frozenset({"constants", "enums", "models_product", "commands", "share", "loop", "views"})

__all__ = [name for name in dir() if not name.startswith("_") and name not in _SUBMODULES]
