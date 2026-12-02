"""Worker 空闲闸门：让「空转轮询」不再持续唤醒托管 Postgres。

背景（第 66 批）：切到 Neon 之后，``RunWorker`` 每 2 秒就要 ``SELECT`` 一次
待领取的 Run。托管库（Neon Free / 类似产品）按「计算单元 × 运行小时」计费，
且要连续 5 分钟没有查询才会自动休眠；只要 Worker 一直轮询，库就永远不会休眠，
免费额度（100 CU-hours/月）会被持续空转吃光，额度耗尽后库被停用、站点直接挂掉。

做法：Web 进程每处理一次真实请求就「touch」一个本地标记文件（纯文件系统操作，
不碰数据库）；Worker 在每轮轮询前看一眼标记文件的 mtime——

* 有活动 → 正常轮询（用户正在用，延迟要求高）；
* 超过 ``WORKER_IDLE_AFTER_SECONDS``（默认 600 秒）无活动 → 完全不碰数据库，
  让托管库自己 scale to zero；等下一次用户请求 touch 标记后，Worker 最多
  ``interval`` 秒内恢复轮询。

这个机制只在「外部托管库 + 按需计费」的场景有意义；本地 SQLite 部署把
``WORKER_IDLE_AFTER_SECONDS`` 设为 0 或负数即可完全关闭（默认行为不变）。
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

logger = logging.getLogger(__name__)

#: 多久没有用户活动就让 Worker 停止轮询（秒）；0/负数 = 关闭闸门。
DEFAULT_IDLE_AFTER_SECONDS = 600.0

#: 标记文件名（放在数据目录里，跟数据库文件同级）。
DEFAULT_MARKER_NAME = "activity.marker"

#: 同一个进程内最多每 5 秒写一次标记，避免每个请求都做一次文件系统写。
_TOUCH_DEBOUNCE_SECONDS = 5.0

_last_touch_at: float = 0.0


def default_marker_path() -> Path:
    """标记文件路径：``ACTIVITY_MARKER_PATH`` 优先，其次数据库所在的 data 目录。"""
    override = (os.environ.get("ACTIVITY_MARKER_PATH") or "").strip()
    if override:
        return Path(override)
    data_dir = (os.environ.get("DATA_DIR") or "").strip()
    if data_dir:
        return Path(data_dir) / DEFAULT_MARKER_NAME
    # backend/services/activity_gate.py -> backend/data/
    return Path(__file__).resolve().parents[1] / "data" / DEFAULT_MARKER_NAME


def touch_activity(
    path: Path | None = None,
    *,
    now: float | None = None,
    debounce: bool = True,
) -> bool:
    """记录「刚刚有用户活动」；返回是否真的写了磁盘。"""
    global _last_touch_at
    stamp = time.time() if now is None else float(now)
    if debounce and (stamp - _last_touch_at) < _TOUCH_DEBOUNCE_SECONDS:
        return False
    target = path or default_marker_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch(exist_ok=True)
        os.utime(target, (stamp, stamp))
    except OSError:  # noqa: BLE001 - 标记写失败只会让 Worker 多轮询，不影响请求
        logger.warning("event=activity.touch_failed path=%s", target, exc_info=True)
        return False
    _last_touch_at = stamp
    return True


def activity_age(path: Path | None = None, *, now: float | None = None) -> float | None:
    """距离上次活动的秒数；标记不存在返回 None。"""
    target = path or default_marker_path()
    try:
        info = target.stat()
    except OSError:
        return None
    current = time.time() if now is None else float(now)
    return max(0.0, current - info.st_mtime)


class ActivityGate:
    """判断 Worker 现在该不该去数据库里找活干。"""

    def __init__(
        self,
        *,
        idle_after_seconds: float = DEFAULT_IDLE_AFTER_SECONDS,
        path: Path | None = None,
    ) -> None:
        self.idle_after_seconds = float(idle_after_seconds)
        self.path = path or default_marker_path()

    @property
    def enabled(self) -> bool:
        return self.idle_after_seconds > 0

    def idle(self, *, now: float | None = None) -> bool:
        """True = 当前应停止轮询（没有近期活动）。"""
        if not self.enabled:
            return False
        current = activity_age(self.path, now=now)
        if current is None:
            # 没有任何活动记录：宁可判空闲，避免刚部署就整夜空转计费。
            return True
        return current >= self.idle_after_seconds

    def seconds_until_idle(self, *, now: float | None = None) -> float:
        """还有多久进入空闲（已空闲/关闭闸门时返回 0）。"""
        if not self.enabled:
            return 0.0
        current = activity_age(self.path, now=now)
        if current is None:
            return 0.0
        return max(0.0, self.idle_after_seconds - current)


__all__ = [
    "DEFAULT_IDLE_AFTER_SECONDS",
    "DEFAULT_MARKER_NAME",
    "ActivityGate",
    "activity_age",
    "default_marker_path",
    "touch_activity",
]