"""RAG 知识库索引构建器。

递归扫描 backend/rag/knowledge/**/*.md，解析 YAML 风格 frontmatter（出处元数据），
按二级标题（##）切片，写入 backend/data/knowledge_base.json（B004）。
所有路径基于 __file__ 相对解析，不依赖启动 cwd。

出处元数据（H3）：每篇知识文档的 frontmatter 至少声明 ``provenance``，并尽量补充
``id/title/publisher/author/source_type/source_url/published/license/attribution``。
索引 metadata 会随每个切片落盘，检索层据此把“无出处”（``unverified``/``none``）
切片挡在审计上下文之外，并把 ``source_url`` 作为真实 ``source_uri``（不再伪造
``kb://`` 伪来源）。缺 frontmatter 的文档仍可入索引，但会标记 ``provenance=unknown``
并记录到构建统计里，便于补齐。

构建健康信号（P2-3）：最近一次构建的统计（切片数、类别、出处分布、缺 frontmatter
文件、错误）保存在 :data:`LAST_BUILD_STATS`，可用 :func:`last_build_stats` 读取，
供 ``/health`` 等观测接口使用；构建失败原因同时进日志，不再静默降级。
"""
import copy
import hashlib
import json
import logging
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from domain.contracts import utc_now_iso
from rag.retriever import INDEX_PATH, INDEX_SCHEMA_VERSION

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[1]
KNOWLEDGE_DIR = BACKEND_DIR / "rag" / "knowledge"

# 仅匹配二级标题（## xxx），不匹配三级及以上（###）。
_HEADING_RE = re.compile(r"^##(?!#)\s+(.+)$")

# 文件开头的 YAML frontmatter（``---`` 起止），兼容 BOM 与行尾空白。
_FRONTMATTER_RE = re.compile(r"^\ufeff?---[ \t]*\n(.*?)\n---[ \t]*\n", re.DOTALL)

#: 合法的出处等级；其它值（含缺失）一律记为 ``unknown``。
PROVENANCE_LEVELS = frozenset({"primary", "secondary", "unverified", "none", "unsourced"})

#: frontmatter 中会随切片写入索引 metadata 的键（均为字符串）。
_EXTRA_META_KEYS = (
    "publisher",
    "author",
    "source_type",
    "license",
    "attribution",
    "note",
    "confidence",
    "sample",
)

#: 最近一次构建的统计（只读用途，见 :func:`last_build_stats`）。
LAST_BUILD_STATS: dict[str, Any] = {}


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """解析文件头 frontmatter，返回 ``(键值字典, 正文)``。

    只支持 ``key: value`` 标量行（知识库文档只需出处元数据），不引入 YAML 依赖；
    无 frontmatter 时返回 ``({}, 原文)``，正文中的 ``# `` 标题保留用于兜底。
    """
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    values: dict[str, str] = {}
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key = key.strip().lower()
        value = value.strip().strip('"').strip("'").strip()
        if key and value:
            values[key] = value
    return values, text[match.end():]


def _provenance_level(frontmatter: dict[str, str]) -> str:
    """frontmatter 的出处等级；缺失/非法值记为 ``unknown``（可检索但计入健康信号）。"""
    value = frontmatter.get("provenance", "").strip().lower()
    return value if value in PROVENANCE_LEVELS else "unknown"


def _document_title(frontmatter: dict[str, str], body: str, md_path: Path) -> str:
    """文档标题：frontmatter.title > 正文一级标题 > 文件名。"""
    if frontmatter.get("title"):
        return frontmatter["title"]
    title_match = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    return title_match.group(1).strip() if title_match else md_path.stem


def _section_metadata(
    *,
    frontmatter: dict[str, str],
    md_path: Path,
    category: str,
    title: str,
    heading: str,
    content: str,
) -> dict[str, Any]:
    """单个切片的 metadata：保留原有三键，追加出处与可追溯字段。"""
    metadata: dict[str, Any] = {
        "source": md_path.name,
        "heading": heading,
        "category": category,
        "doc_id": frontmatter.get("id") or md_path.stem,
        "title": title,
        "provenance": _provenance_level(frontmatter),
        "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }
    source_url = frontmatter.get("source_url")
    if source_url:
        # 真实出处 URL 优先；检索层直接把它当 source_uri，避免 kb:// 伪来源。
        metadata["source_uri"] = source_url
    published = frontmatter.get("published")
    if published:
        metadata["source_date"] = published
    for key in _EXTRA_META_KEYS:
        value = frontmatter.get(key)
        if value:
            metadata[key] = value
    return metadata


def _split_by_heading(text: str, fallback_heading: str) -> list[tuple[str, str]]:
    """按二级标题切片，返回 (heading, content) 列表。

    首个标题之前的内容归属 fallback_heading（通常为文件标题）。
    """
    sections: list[tuple[str, str]] = []
    current_heading = fallback_heading
    lines: list[str] = []
    for line in text.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            if lines:
                sections.append((current_heading, "\n".join(lines).strip()))
            current_heading = m.group(1).strip()
            lines = []
        else:
            lines.append(line)
    if lines:
        sections.append((current_heading, "\n".join(lines).strip()))
    return sections


def iter_knowledge_documents(
    stats: dict[str, Any] | None = None,
) -> tuple[list[str], list[dict]]:
    """扫描 knowledge 目录，返回 (documents, metadatas)。

    ``stats`` 传入可变字典时会填充构建统计（文件数、切片数、类别/出处分布、
    缺 frontmatter 文件），供 :func:`build_index` 与 :func:`last_build_stats` 使用。
    """
    documents: list[str] = []
    metadatas: list[dict] = []
    counters: dict[str, Any] = {
        "files": 0,
        "files_without_frontmatter": [],
        "files_skipped": [],
        "chunks": 0,
        "categories": Counter(),
        "provenance": Counter(),
    }
    if not KNOWLEDGE_DIR.exists():
        logger.warning("知识库目录不存在，索引为空：%s", KNOWLEDGE_DIR)
        if stats is not None:
            stats.update(dict(counters))
            stats["error"] = f"knowledge_dir_missing: {KNOWLEDGE_DIR}"
        return documents, metadatas

    for md_path in sorted(KNOWLEDGE_DIR.rglob("*.md")):
        counters["files"] += 1
        try:
            text = md_path.read_text(encoding="utf-8")
        except OSError:
            logger.warning("知识库文档读取失败，已跳过：%s", md_path.name)
            counters["files_skipped"].append(md_path.name)
            continue

        frontmatter, body = _parse_frontmatter(text)
        if not frontmatter:
            counters["files_without_frontmatter"].append(md_path.name)
        rel = md_path.relative_to(KNOWLEDGE_DIR)
        category = rel.parts[0] if len(rel.parts) > 1 else ""
        title = _document_title(frontmatter, body, md_path)

        for heading, content in _split_by_heading(body, title):
            if not content or len(content) < 20:
                continue
            documents.append(content)
            metadatas.append(
                _section_metadata(
                    frontmatter=frontmatter,
                    md_path=md_path,
                    category=category,
                    title=title,
                    heading=heading,
                    content=content,
                )
            )
            counters["chunks"] += 1
            if category:
                counters["categories"][category] += 1
            counters["provenance"][metadatas[-1]["provenance"]] += 1

    missing = counters["files_without_frontmatter"]
    if missing:
        logger.warning(
            "知识库有 %d 篇文档缺少 frontmatter 出处元数据，将标记 provenance=unknown：%s",
            len(missing),
            missing,
        )
    if stats is not None:
        stats.update(
            {
                "files": counters["files"],
                "files_without_frontmatter": list(counters["files_without_frontmatter"]),
                "files_skipped": list(counters["files_skipped"]),
                "chunks": counters["chunks"],
                "categories": dict(sorted(counters["categories"].items())),
                "provenance": dict(sorted(counters["provenance"].items())),
            }
        )
    return documents, metadatas


def last_build_stats() -> dict[str, Any]:
    """最近一次索引构建的统计快照（深拷贝，调用方可安全序列化）。"""
    return copy.deepcopy(LAST_BUILD_STATS)


def _record_build(stats: dict[str, Any]) -> None:
    LAST_BUILD_STATS.clear()
    LAST_BUILD_STATS.update(stats)


def build_index() -> int:
    """重建索引文件（原子写），返回切片数量。"""
    stats: dict[str, Any] = {"started_at": utc_now_iso(), "error": None, "chunks": 0}
    try:
        documents, metadatas = iter_knowledge_documents(stats)
        INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(INDEX_PATH.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "index_version": INDEX_SCHEMA_VERSION,
                        "built_at": utc_now_iso(),
                        "documents": documents,
                        "metadatas": metadatas,
                    },
                    f,
                    ensure_ascii=False,
                )
            os.replace(tmp_name, INDEX_PATH)
        except OSError:
            logger.exception("RAG 索引写入失败")
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        stats.update({"chunks": len(documents), "documents": len(documents), "finished_at": utc_now_iso()})
        _record_build(stats)
        logger.info(
            "RAG 知识库索引已构建：%d 个切片，出处分布 %s",
            len(documents),
            stats.get("provenance", {}),
        )
        return len(documents)
    except Exception as exc:  # noqa: BLE001 - 记录失败原因后原样重抛，不静默降级（P2-3）
        stats["error"] = f"{type(exc).__name__}: {exc}"
        stats["finished_at"] = utc_now_iso()
        _record_build(stats)
        logger.error("RAG 索引构建失败：%s", stats["error"])
        raise


def build_if_stale() -> int:
    """索引文件不存在或比 knowledge 目录旧时重建；返回本次新建的切片数（未重建返回 0）。"""
    if not INDEX_PATH.exists():
        logger.info("RAG 索引不存在，触发构建：%s", INDEX_PATH)
        return build_index()
    try:
        index_mtime = INDEX_PATH.stat().st_mtime
        newest = max((p.stat().st_mtime for p in KNOWLEDGE_DIR.rglob("*.md")), default=0.0)
    except OSError as exc:
        logger.warning("RAG 索引状态检查失败（%s），触发重建", exc)
        return build_index()
    if newest > index_mtime:
        logger.info("RAG 索引比知识库旧，触发重建：%s", INDEX_PATH)
        return build_index()
    logger.info("RAG 索引已是最新，跳过重建：%s", INDEX_PATH)
    return 0


__all__ = [
    "KNOWLEDGE_DIR",
    "LAST_BUILD_STATS",
    "PROVENANCE_LEVELS",
    "build_if_stale",
    "build_index",
    "iter_knowledge_documents",
    "last_build_stats",
]
