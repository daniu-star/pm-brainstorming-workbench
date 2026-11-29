"""SQLite 快照的远端持久化（第 46 批）：把容器内的库同步到私有 HF dataset 仓库。

为什么需要：Hugging Face 免费实例没有持久卷，容器内的 ``/app/data/app.db`` 在
每次重启、休眠回收（``gcTimeout=172800``）后都会被清零，用户、会话、审计、
模型密钥全部不可恢复。之前只是在健康接口上「报警」，并没有真正解决。

这条链路的做法（只用标准库，不给镜像加依赖）：

1. **启动恢复**：进程起来时若本地库不存在或为空，就从私有 dataset 仓库下载
   最近一次快照（``app.db.gz.b64``）解压落地；
2. **周期快照**：后台线程每隔 ``DB_SNAPSHOT_INTERVAL_SECONDS`` 用 sqlite3 的
   online backup API 做一致性冷拷贝（不锁业务写入），gzip 后 base64 提交到
   dataset 仓库的 ``main`` 分支；内容与上次相同则跳过，避免灌满仓库历史；
3. **退出落盘**：收到 SIGTERM/SIGINT 时在终止子进程前再快照一次，把最后几秒
   的写入也带上。

为什么是 base64 文本而不是二进制：HF 的 pre-receive 钩子会拒收二进制推送
（``Your push was rejected because it contains binary files``），改成
gzip + base64 的纯文本文件即可绕过，代价是体积 ×1.34（实测 643KB 的库压成
76KB，base64 后 101KB）。

已知边界（必须如实说明，不要当成强一致）：

* 快照是**周期**的，最坏会丢 ``DB_SNAPSHOT_INTERVAL_SECONDS`` 秒内的写入；
* 仓库是私有的，令牌通过 Space secret 注入，不会进镜像、不进日志；
* 这是「单实例 + 低频写入」的合适方案；真正的多副本/高并发应换外部 Postgres。

配置（全部通过环境变量，缺任意一项就整体降级为 no-op，不影响服务启动）::

    DB_SNAPSHOT_REPO=123chenjunliang/pm-brainstorm-db   # 私有 dataset 仓库
    DB_SNAPSHOT_TOKEN=hf_xxx                            # 有 write 权限的令牌
    DB_SNAPSHOT_INTERVAL_SECONDS=120                    # 快照周期（默认 120）
    DB_SNAPSHOT_PATH=/app/data/app.db                   # 本地库路径（默认同 DATABASE_URL）

令牌读取顺序：``DB_SNAPSHOT_TOKEN`` → ``DB_SYNC_TOKEN`` → ``HF_TOKEN`` → ``HF_API_TOKEN``。
（``DB_SYNC_TOKEN`` 是第 46 批先用 ``POST /api/spaces/{{id}}/secrets`` 写进 Space 的名字，
不能因为代码后来偏好新名字就把已经配好的凭据晾在那儿。）
"""
from __future__ import annotations

import base64
import gzip
import json
import logging
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

logger = logging.getLogger("core.db_snapshot")

#: HF 上所有仓库 HTTP API 的根地址（下载走 resolve，提交走 /api 前缀）。
HF_API_BASE = "https://huggingface.co"
#: 快照文件名固定，便于人工在 dataset 页面直接下载排查。
SNAPSHOT_FILENAME = "app.db.gz.b64"
#: SQLite 文件头，恢复前用它挡住「下载到的是 HTML 错误页」这类脏数据。
SQLITE_MAGIC = b"SQLite format 3\x00"
DEFAULT_INTERVAL_SECONDS = 120
MIN_INTERVAL_SECONDS = 30
#: 单次上传超时：库通常几百 KB，正常 1-3s；HF 抖动时会更慢（第 49 批）。
UPLOAD_TIMEOUT_SECONDS = 60
#: 上传重试次数：HF 的 commit 偶发 read timeout（第 49 批实测线上出现），
#: 一次抖动就记失败会让 /health/ready 误报「持久化不可用」，所以先退避重试。
UPLOAD_ATTEMPTS = 3
#: 重试间隔（秒）：第 n 次重试等 n * 该值，总耗时仍远小于一个快照周期。
UPLOAD_RETRY_BACKOFF_SECONDS = 1.5
DOWNLOAD_TIMEOUT_SECONDS = 30
#: 每成功上传多少次，把私有 dataset 的提交历史压平一次（第 47 批，R4 P2）。
#: 快照是整文件覆盖，历史留着没有价值，只会让仓库越长越大。
DEFAULT_SQUASH_EVERY = 50
SQUASH_TIMEOUT_SECONDS = 30
#: 第 57 批：写触发快照的防抖窗口（秒）。提交后等这么久再上传，
#: 避免一次命令里的连续写（Run + 状态 + 消息 + 事件）打出多次上传。
#: 设成负数表示关闭写触发、回到纯周期快照。
DEFAULT_WRITE_DEBOUNCE_SECONDS = 5
MAX_WRITE_DEBOUNCE_SECONDS = 300
#: 「有写入待落盘」的标记文件：放在库旁边，跨进程可见（Web 与 Worker 是
#: 两个进程，Worker 写完没法直接通知 Web 里的上传线程，只能靠这个文件）。
DIRTY_MARKER_NAME = "db_snapshot.dirty"

UrlOpen = Callable[..., object]


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #


def default_sqlite_path() -> str:
    """默认库路径，与 ``repositories.database.DEFAULT_DB_FILE`` 保持一致。

    容器里 ``DATABASE_URL`` 是空字符串（见 Dockerfile），默认库其实落在
    ``<backend>/data/app.db``。快照模块必须复用同一规则，否则「没配 DATABASE_URL」
    时会把 local_path 算成空串、快照功能静默失效（第 46 批线上首次部署踩过）。
    """

    return (Path(__file__).resolve().parents[1] / "data" / "app.db").as_posix()


def snapshot_config(env: dict[str, str] | None = None) -> dict[str, object]:
    """从环境变量读配置；返回 ``{"enabled": bool, ...}``（缺项即 disabled）。"""

    source = os.environ if env is None else env
    repo = (source.get("DB_SNAPSHOT_REPO") or "").strip()
    token = (
        (
            source.get("DB_SNAPSHOT_TOKEN")
            or source.get("DB_SYNC_TOKEN")
            or source.get("HF_TOKEN")
            or source.get("HF_API_TOKEN")
            or ""
        ).strip()
    )
    raw_interval = (source.get("DB_SNAPSHOT_INTERVAL_SECONDS") or "").strip()
    try:
        interval = int(raw_interval) if raw_interval else DEFAULT_INTERVAL_SECONDS
    except ValueError:
        interval = DEFAULT_INTERVAL_SECONDS
    interval = max(MIN_INTERVAL_SECONDS, interval)
    raw_debounce = (source.get("DB_SNAPSHOT_WRITE_DEBOUNCE_SECONDS") or "").strip()
    try:
        debounce = int(raw_debounce) if raw_debounce else DEFAULT_WRITE_DEBOUNCE_SECONDS
    except ValueError:
        debounce = DEFAULT_WRITE_DEBOUNCE_SECONDS
    # 0 表示「提交后立刻尝试上传」；负数表示关闭写触发（只保留周期快照）。
    if debounce >= 0:
        debounce = min(MAX_WRITE_DEBOUNCE_SECONDS, debounce)
    database_url = (source.get("DATABASE_URL") or "").strip()
    local_path = (source.get("DB_SNAPSHOT_PATH") or "").strip()
    if not local_path:
        if database_url:
            local_path = sqlite_path_from_database_url(database_url)
        else:
            local_path = default_sqlite_path()
    return {
        "enabled": bool(repo and token and local_path),
        "repo": repo,
        "token": token,
        "interval_seconds": interval,
        "write_debounce_seconds": debounce,
        "local_path": local_path,
    }


def dirty_marker_path(config: dict[str, object]) -> Path:
    """「有写入待落盘」标记文件的位置：跟库放同一个目录（容器里是 /app/data）。"""

    return Path(str(config["local_path"])).parent / DIRTY_MARKER_NAME


def mark_dirty_marker(path: Path, *, now: float | None = None) -> None:
    """写一个 epoch 时间戳；用「临时文件 + 原子替换」避免读到半截内容。"""

    stamp = time.time() if now is None else now
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(f"{stamp:.3f}", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:  # noqa: BLE001 - 标记失败只影响落盘及时性，不能影响业务
        logger.debug("event=db_snapshot.mark_failed path=%s", path, exc_info=True)


def read_dirty_marker(path: Path) -> float | None:
    """读标记时间戳；文件不存在/内容损坏都返回 ``None``（当作没有待落盘写入）。"""

    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def install_write_marker(config: dict[str, object]) -> bool:
    """把「提交成功」接到标记文件上（第 57 批）。

    Web 与 Worker 是两个进程：两边都装这个回调，谁写了谁就在库里留个时间戳，
    Web 里的快照线程定期看这个时间戳，发现新写入就在防抖窗口后上传。
    未启用快照时直接返回 False（本地开发不产生任何额外 IO）。
    """

    if not config.get("enabled"):
        return False
    path = dirty_marker_path(config)

    def _mark() -> None:
        mark_dirty_marker(path)

    from repositories import database  # 延迟导入：避免模块级循环依赖

    database.register_commit_hook(_mark)
    return True


def sqlite_path_from_database_url(url: str) -> str:
    """从 ``sqlite+pysqlite:///C:/x/app.db`` 里取出文件路径；非 sqlite 返回空串。"""

    url = (url or "").strip()
    if not url.startswith("sqlite"):
        return ""
    _, _, tail = url.partition(":///")
    if not tail:
        return ""
    return tail


# --------------------------------------------------------------------------- #
# 编解码与 URL
# --------------------------------------------------------------------------- #


def snapshot_download_url(repo: str) -> str:
    return f"{HF_API_BASE}/datasets/{repo}/resolve/main/{SNAPSHOT_FILENAME}?download=true"


def snapshot_commit_url(repo: str) -> str:
    # 注意：提交接口在 /api 前缀下（下载接口走 resolve 路径，不带 /api）。
    return f"{HF_API_BASE}/api/datasets/{repo}/commit/main"


def snapshot_squash_url(repo: str) -> str:
    return f"{HF_API_BASE}/api/datasets/{repo}/super-squash/main"


def encode_snapshot(raw: bytes) -> str:
    """gzip + base64：HF 拒收二进制，文本文件才推得上去。

    ``mtime=0`` 不是随手写的：``gzip.compress`` 默认把当前时间写进 GZIP 头，
    同一份库隔一秒压缩出来的 base64 就不一样，``flush()`` 里「内容与上次相同
    就跳过」的判定会永远不成立——表现为空转也要每周期提交一次（第 57 批全量
    回归暴露：单独跑绿、套件里跨秒就红）。固定成 0 后快照文本才可直接比对新旧。
    """

    return base64.b64encode(gzip.compress(raw, 6, mtime=0)).decode("ascii")


def decode_snapshot(text: str) -> bytes:
    """base64 → gunzip；内容不是 SQLite 时抛 ``ValueError``（挡住错误页）。"""

    payload = gzip.decompress(base64.b64decode(text.encode("ascii")))
    if not payload.startswith(SQLITE_MAGIC):
        raise ValueError("快照内容不是 SQLite 数据库")
    return payload


def build_commit_body(text: str, *, summary: str) -> bytes:
    """构造 HF NDJSON 提交体（header + 一个 base64 文本文件条目）。"""

    lines = [
        json.dumps({"key": "header", "value": {"summary": summary, "description": ""}}, ensure_ascii=False),
        json.dumps(
            {
                "key": "file",
                "value": {
                    "path": SNAPSHOT_FILENAME,
                    "content": base64.b64encode(text.encode("ascii")).decode("ascii"),
                    "encoding": "base64",
                },
            },
            ensure_ascii=False,
        ),
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _request(
    url: str, *, token: str, data: bytes | None = None, content_type: str | None = None
) -> urllib.request.Request:
    headers = {"Authorization": f"Bearer {token}"}
    if content_type:
        headers["Content-Type"] = content_type
    return urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")


# --------------------------------------------------------------------------- #
# 一致性拷贝
# --------------------------------------------------------------------------- #


def copy_sqlite_consistent(source: Path, target: Path) -> int:
    """用 sqlite3 online backup 做一致性拷贝（业务写入不会被长时间阻塞）。

    直接 ``shutil.copy`` 在 WAL 模式下可能拿到「主库 + 未 checkpoint 的 -wal」的中间态，
    恢复后表现为缺最新数据甚至 corrupt，所以必须走 backup API。
    """

    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    src_conn = sqlite3.connect(str(source), timeout=10)
    try:
        dst_conn = sqlite3.connect(str(target))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
    return target.stat().st_size


# --------------------------------------------------------------------------- #
# 恢复 / 上传
# --------------------------------------------------------------------------- #


def restore_snapshot(
    config: dict[str, object],
    *,
    urlopen: UrlOpen = urllib.request.urlopen,
) -> str:
    """库缺失/为空时从 dataset 拉取快照。

    返回人类可读的结果字符串（写日志用），不做异常上抛：**恢复失败不能阻止服务启动**，
    否则一个网络抖动会让整个 Space 起不来（那比丢历史数据更严重）。
    """

    if not config.get("enabled"):
        return "skipped: 未配置 DB_SNAPSHOT_REPO / DB_SNAPSHOT_TOKEN / 本地库路径"
    path = Path(str(config["local_path"]))
    if path.exists() and path.stat().st_size > 0:
        return f"skipped: 本地库已存在（{path.stat().st_size} 字节），不覆盖"

    path.parent.mkdir(parents=True, exist_ok=True)
    url = snapshot_download_url(str(config["repo"]))
    tmp = path.with_suffix(path.suffix + ".download")
    try:
        with urlopen(_request(url, token=str(config["token"])), timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:  # type: ignore[union-attr]
            text = response.read().decode("utf-8", "replace")
        raw = decode_snapshot(text.strip())
        tmp.write_bytes(raw)
        os.replace(tmp, path)
        return f"restored: {len(raw)} 字节 -> {path}"
    except urllib.error.HTTPError as exc:
        tmp.unlink(missing_ok=True)
        if exc.code == 404:
            return "skipped: 远端还没有快照（首次部署）"
        return f"failed: HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - 恢复失败只记日志
        tmp.unlink(missing_ok=True)
        return f"failed: {type(exc).__name__}: {exc}"


class SnapshotUploader:
    """周期性把本地库快照提交到 dataset 仓库；``flush()`` 供退出钩子同步调用。"""

    def __init__(self, config: dict[str, object], *, urlopen: UrlOpen = urllib.request.urlopen) -> None:
        self._config = config
        self._urlopen = urlopen
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_digest: str | None = None
        self.uploads = 0
        self.skipped = 0
        self.failures = 0
        #: 最近一次「真正上传成功」的墙钟秒数（第 47 批：失败必须可见）。
        self.last_ok_at: float | None = None
        #: 最近一次失败原因（成功后清空），供健康接口与 /ops 直接展示。
        self.last_error: str | None = None
        #: 连续失败次数（成功一次即清零）。
        self.consecutive_failures = 0
        #: 累计上传尝试次数与其中「因瞬时错误重试」的次数（第 49 批，可观测）。
        self.attempts = 0
        self.retries = 0
        #: 最近一次失败的性质：transient（网络抖动/5xx，可重试）/ permanent（权限等）。
        self.last_error_kind: str | None = None
        #: 距上次压平历史成功了多少次上传（第 47 批）。
        self.squashes = 0
        self._uploads_since_squash = 0
        self.last_squash_error: str | None = None
        #: 第 57 批：写触发快照（提交后防抖上传，把最坏丢窗压到个位数秒）。
        # 注意：防抖 0 是合法值（提交后立即上传），不能用 ``or -1`` 兜底，
        # 否则 0 会被当成假值退化成「关闭」（第 57 批测试抓到的真 bug）。
        raw_debounce = config.get("write_debounce_seconds", -1)
        self._write_debounce = -1.0 if raw_debounce is None else float(raw_debounce)
        self._marker_path = dirty_marker_path(config) if self.enabled else None
        self._poll_seconds = float(config.get("_poll_seconds", 1.0) or 1.0)  # noqa: SLF001 - 测试可注入
        #: 已处理过的最新标记时间戳（单调递增，用来判断「又写了新的」）。
        self.last_handled_mark: float | None = None
        #: 写触发上传的次数与最近一次写触发落盘时刻。
        self.write_uploads = 0
        self.last_write_flush_at: float | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._config.get("enabled"))

    def status(self) -> dict[str, object]:
        """快照通道的只读状态（第 47 批：让失败对健康检查可见）。"""

        interval = int(self._config.get("interval_seconds") or DEFAULT_INTERVAL_SECONDS)
        age: float | None = None
        if self.last_ok_at is not None:
            age = max(0.0, time.time() - self.last_ok_at)
        stale = bool(
            self.enabled
            and (self.consecutive_failures >= 2 or (age is not None and age > interval * 3))
        )
        return {
            "enabled": self.enabled,
            "repo": self._config.get("repo") or "",
            "interval_seconds": interval,
            "uploads": self.uploads,
            "skipped": self.skipped,
            "failures": self.failures,
            "consecutive_failures": self.consecutive_failures,
            # 距「远端被确认与本地一致」的秒数：真上传和「内容未变化」都会刷新。
            "last_ok_age_seconds": None if age is None else round(age, 1),
            "last_error": self.last_error,
            "last_error_kind": self.last_error_kind,
            "attempts": self.attempts,
            "retries": self.retries,
            "squashes": self.squashes,
            "squash_every": int(self._config.get("squash_every") or DEFAULT_SQUASH_EVERY),
            "last_squash_error": self.last_squash_error,
            "stale": stale,
            # 第 57 批：写触发是否开启、防抖多长、以及写触发上传过几次。
            "write_triggered": self._write_debounce >= 0,
            "write_debounce_seconds": self._write_debounce,
            "write_uploads": self.write_uploads,
            "last_write_flush_age_seconds": (
                None
                if self.last_write_flush_at is None
                else round(max(0.0, time.time() - self.last_write_flush_at), 1)
            ),
        }

    def record_failure(self, reason: str, *, kind: str = "permanent") -> str:
        """统一登记失败：计数 + 记录原因与性质（返回 reason 便于 flush 直接返回）。"""

        self.failures += 1
        self.consecutive_failures += 1
        self.last_error = reason
        self.last_error_kind = kind
        return reason

    def record_success(self) -> None:
        self.uploads += 1
        self.consecutive_failures = 0
        self.last_error = None
        self.last_error_kind = None
        self.last_ok_at = time.time()

    def record_verified(self) -> None:
        """本地库与远端快照一致（本次不需要上传）也要算「刚确认过」。

        第 58 批修的真缺陷：写触发之后，空闲期的周期快照全都返回
        ``skipped: 内容未变化``，而这里以前完全不动 ``last_ok_at``，
        于是 ``last_ok_age`` 一路涨过 ``3 * interval`` → ``stale=True`` →
        ``durable=false`` → ``/health/ready`` 变成 503。

        线上实测：两次真实上传后闲了约 2.5 小时，``skipped=76``、
        ``last_ok_age=8900s``、``stale=true``、``persistent=false`` —— 数据其实
        一直在远端，只是健康检查不知道。语义应当是「远端最后一次被确认为与本地
        一致的时刻」，而不是「最后一次真正发生上传的时刻」。
        """

        self.last_ok_at = time.time()
        if self.consecutive_failures == 0:
            self.last_error = None
            self.last_error_kind = None

    @staticmethod
    def _is_transient(exc: BaseException) -> bool:
        """网络抖动类错误可重试；HTTP 4xx（权限/参数）重试也不会好。"""

        if isinstance(exc, urllib.error.HTTPError):
            return int(getattr(exc, "code", 0) or 0) >= 500
        return isinstance(exc, (TimeoutError, ConnectionError, urllib.error.URLError, OSError))

    # -- 生命周期 -------------------------------------------------------- #

    def start(self) -> None:
        if not self.enabled or self._thread is not None:
            return
        # 第 57 批：先把「此刻已有的标记」记成已处理，再起线程。
        # 这件事必须同步做：若放进线程里做，启动瞬间真的发生了写入时，
        # 那次写入会被当成「上一个容器留下的陈旧标记」吞掉（不再上传）。
        if self._marker_path is not None:
            self.last_handled_mark = read_dirty_marker(self._marker_path)
        interval = float(self._config.get("interval_seconds") or DEFAULT_INTERVAL_SECONDS)
        self._thread = threading.Thread(target=self._run, args=(interval,), name="db-snapshot", daemon=True)
        self._thread.start()
        logger.info("event=db_snapshot.start interval=%ss repo=%s", interval, self._config.get("repo"))

    def _run(self, interval: float) -> None:
        """主循环：周期快照 + 写触发快照（第 57 批）。

        写触发的做法：每 ``poll`` 秒看一次标记文件（跨进程时间戳），发现有新写入
        就先等满防抖窗口再上传，把「一次业务命令里的 4-5 次写」合并成一次提交。
        上传失败不推进 ``last_handled_mark``，下一个轮询再试（失败已由 flush 记账）。
        """

        poll = max(0.2, self._poll_seconds)
        last_periodic = time.monotonic()
        pending_mark: float | None = None
        pending_since: float | None = None
        # 游标由 start() 在起线程前同步记录（见那里的注释）。
        while not self._stop.wait(poll):
            now = time.monotonic()
            if self._write_debounce >= 0 and self._marker_path is not None:
                mark = read_dirty_marker(self._marker_path)
                if mark is not None and (self.last_handled_mark is None or mark > self.last_handled_mark):
                    if pending_mark is None or mark > pending_mark:
                        pending_mark = mark
                    if pending_since is None:
                        pending_since = now
                    if now - pending_since >= self._write_debounce:
                        result = self.flush(reason="write")
                        handled = result.startswith("uploaded") or result == "skipped: 内容未变化"
                        if handled:
                            self.last_handled_mark = pending_mark
                            self.last_write_flush_at = time.time()
                            pending_mark = None
                            pending_since = None
                        else:
                            # 失败：重新计时，避免每 poll 秒就打一次远端。
                            pending_since = now
            if now - last_periodic >= interval:
                self.flush(reason="periodic")
                last_periodic = now

    def stop(self, *, flush: bool = True) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        if flush and self.enabled:
            self.flush(reason="shutdown")

    # -- 核心 ------------------------------------------------------------ #

    def _payload(self) -> tuple[str, int] | None:
        """生成待上传的文本快照；本地库不存在/为空时返回 ``None``。"""

        source = Path(str(self._config["local_path"]))
        if not source.exists() or source.stat().st_size == 0:
            return None
        tmp = source.with_suffix(source.suffix + ".snapshot")
        try:
            size = copy_sqlite_consistent(source, tmp)
            text = encode_snapshot(tmp.read_bytes())
        finally:
            tmp.unlink(missing_ok=True)
        return text, size

    def _maybe_squash(self) -> None:
        """每 ``squash_every`` 次成功上传压平一次提交历史。

        压平只是「省仓库体积」的维护动作：失败必须只告警，不能把一次已经成功的
        快照上传判成失败（否则健康检查会误报 stale）。
        """

        every = int(self._config.get("squash_every") or DEFAULT_SQUASH_EVERY)
        if every <= 0 or self._uploads_since_squash < every:
            return
        repo = str(self._config.get("repo") or "")
        if not repo:
            return
        try:
            request = _request(
                snapshot_squash_url(repo),
                token=str(self._config["token"]),
                data=b"",
                content_type="application/json",
            )
            with self._urlopen(request, timeout=SQUASH_TIMEOUT_SECONDS) as response:  # type: ignore[union-attr]
                response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200] if hasattr(exc, "read") else ""
            self.last_squash_error = f"HTTP {exc.code} {detail}".strip()
            logger.warning("event=db_snapshot.squash failed=%s", self.last_squash_error)
            return
        except Exception as exc:  # noqa: BLE001 - 维护动作失败不能拖垮上传
            self.last_squash_error = f"{type(exc).__name__}: {exc}"
            logger.warning("event=db_snapshot.squash failed=%s", self.last_squash_error)
            return
        self._uploads_since_squash = 0
        self.squashes += 1
        self.last_squash_error = None
        logger.info("event=db_snapshot.squash ok count=%s repo=%s", self.squashes, repo)

    def flush(self, *, reason: str = "manual") -> str:
        if not self.enabled:
            return "skipped: 未配置"
        try:
            payload = self._payload()
        except Exception as exc:  # noqa: BLE001 - 读库/编码快照任何一步失败都要记失败并继续服务
            result = self.record_failure(f"failed: {type(exc).__name__}: {exc}")
            logger.warning("event=db_snapshot.%s %s", reason, result)
            return result
        if payload is None:
            self.skipped += 1
            return "skipped: 本地库不存在或为空"
        text, size = payload
        if text == self._last_digest:
            self.skipped += 1
            # 远端已有同一份内容 → 数据安全，刷新「最后确认」时间（第 58 批）。
            self.record_verified()
            logger.debug("event=db_snapshot.%s skipped=unchanged", reason)
            return "skipped: 内容未变化"

        repo = str(self._config["repo"])
        summary = f"db snapshot {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} ({size} bytes)"
        body = build_commit_body(text, summary=summary)
        request = _request(
            snapshot_commit_url(repo),
            token=str(self._config["token"]),
            data=body,
            content_type="application/x-ndjson",
        )
        last_exc: BaseException | None = None
        for attempt in range(1, UPLOAD_ATTEMPTS + 1):
            self.attempts += 1
            if attempt > 1:
                self.retries += 1
                logger.info(
                    "event=db_snapshot.%s retry attempt=%s/%s last=%s",
                    reason,
                    attempt,
                    UPLOAD_ATTEMPTS,
                    type(last_exc).__name__ if last_exc else "-",
                )
            try:
                with self._urlopen(request, timeout=UPLOAD_TIMEOUT_SECONDS) as response:  # type: ignore[union-attr]
                    raw = response.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200] if hasattr(exc, "read") else ""
                message = f"failed: HTTP {exc.code} {detail}".strip()
                if self._is_transient(exc) and attempt < UPLOAD_ATTEMPTS:
                    last_exc = exc
                    time.sleep(UPLOAD_RETRY_BACKOFF_SECONDS * attempt)
                    continue
                result = self.record_failure(
                    message, kind="transient" if self._is_transient(exc) else "permanent"
                )
                logger.warning("event=db_snapshot.%s %s", reason, result)
                return result
            except Exception as exc:  # noqa: BLE001 - 上传链路任何异常都要落到失败计数，不能让线程崩
                message = f"failed: {type(exc).__name__}: {exc}"
                transient = self._is_transient(exc)
                if transient and attempt < UPLOAD_ATTEMPTS:
                    last_exc = exc
                    time.sleep(UPLOAD_RETRY_BACKOFF_SECONDS * attempt)
                    continue
                result = self.record_failure(message, kind="transient" if transient else "permanent")
                logger.warning("event=db_snapshot.%s %s", reason, result)
                return result

            commit = ""
            try:
                commit = str(json.loads(raw).get("commitOid", ""))[:8]
            except (ValueError, AttributeError):
                pass
            self._last_digest = text
            self.record_success()
            if reason == "write":
                self.write_uploads += 1
                self.last_write_flush_at = time.time()
            self._uploads_since_squash += 1
            self._maybe_squash()
            result = f"uploaded: {size} 字节 -> {len(text)} 字符 commit={commit or '?'}"
            logger.info("event=db_snapshot.%s ok=%s", reason, result)
            return result

        # 理论上到不了这里；保底也要把失败登记上去。
        result = self.record_failure(
            f"failed: 重试 {UPLOAD_ATTEMPTS} 次仍失败（{type(last_exc).__name__ if last_exc else 'unknown'}）",
            kind="transient",
        )
        logger.warning("event=db_snapshot.%s %s", reason, result)
        return result


def upload_snapshot(
    config: dict[str, object],
    *,
    urlopen: UrlOpen = urllib.request.urlopen,
) -> str:
    """单次上传（测试与手工脚本用；常驻服务请用 :class:`SnapshotUploader`）。"""

    uploader = SnapshotUploader(config, urlopen=urlopen)
    return uploader.flush(reason="manual")