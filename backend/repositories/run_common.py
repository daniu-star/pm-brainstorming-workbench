"""run 仓储共享常量、日志与内部工具（由 run_repo 拆出）。

本模块只放多个 run_* 簇共用、且不依赖任何仓储函数的内容，避免子模块与
facade（``run_repo``）之间出现循环导入。
"""

from __future__ import annotations

import logging

from domain.contracts import RunStatus


logger = logging.getLogger("repositories.run_repo")

#: queued/running/interrupted 都算「占位中」，cancel_requested 也算活动。
ACTIVE_RUN_STATUSES = (
    RunStatus.queued.value,
    RunStatus.running.value,
    RunStatus.interrupted.value,
    RunStatus.cancel_requested.value,
)

MAX_EVENT_SEQ_ATTEMPTS = 3


def _value(item: Any) -> Any:
    return getattr(item, "value", item)
