"""Round 154 簇 H 回归测试：RAG 角色加权（H2）、知识库出处（H3）、素材授权（H4）、检索健康信号。

所有用例使用临时索引，不读取也不修改仓库内的真实知识库索引
（H4 用例只读校验 `frontend/public` 的清单文件与文件哈希）。
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from rag import index_builder, retriever
from rag.contracts import RetrievalHit
from rag.index_builder import iter_knowledge_documents
from rag.retriever import (
    PROVENANCE_BLOCKED,
    RAGRetriever,
    ROLE_CATEGORY_PREFERENCE,
    health,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_DIR = REPO_ROOT / "frontend" / "public"
REAL_CATEGORIES = frozenset(
    {"methodologies", "case_studies", "frameworks", "benchmarks", "ux", "process", "user-research"}
)


def _write_index(path: Path, documents: list[str], metadatas: list[dict[str, Any]]) -> None:
    payload = {"index_version": 1, "documents": documents, "metadatas": metadatas}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _repo_knowledge_index(tmpdir: str) -> Path:
    documents, metadatas = iter_knowledge_documents()
    assert documents and len(documents) == len(metadatas)
    path = Path(tmpdir) / "knowledge_base.json"
    _write_index(path, documents, metadatas)
    return path


def _role_ids() -> list[str]:
    from domain.contracts.enums import RoleCode

    return [str(member) for member in RoleCode]


class H2RolePreferenceTests(unittest.TestCase):
    """H2：八席检索退化为同一套切片 → 每个角色都要有能落地的偏好类别。"""

    def test_every_role_has_preference(self) -> None:
        for role in _role_ids():
            self.assertIn(role, ROLE_CATEGORY_PREFERENCE, role)
            self.assertTrue(ROLE_CATEGORY_PREFERENCE[role], role)

    def test_preferences_cover_real_index_categories(self) -> None:
        for role in _role_ids():
            preferences = ROLE_CATEGORY_PREFERENCE[role]
            overlap = preferences & REAL_CATEGORIES
            self.assertTrue(
                overlap,
                f"{role} 的偏好类别 {sorted(preferences)} 与索引类别无交集，角色加权会落空",
            )

    def test_preference_ranking_gives_each_role_its_own_category(self) -> None:
        # 合成语料：每个类别一篇文档，且都命中同一个查询词“增长”。
        # 基础分相同，只有角色偏好加权（ROLE_CATEGORY_BOOST）能改变排序。
        entries = {
            "ux": "增长 用户体验",
            "process": "增长 流程 迭代",
            "user-research": "增长 用户研究 访谈",
            "case_studies": "增长 案例 复盘",
            "frameworks": "增长 框架",
            "methodologies": "增长 方法论",
            "benchmarks": "增长 基准 指标",
            "business": "增长 商业模式",
            "pricing": "增长 定价",
            "architecture": "增长 架构",
            "security": "增长 安全",
        }
        documents = [f"{text}，用于验证角色偏好。" for text in entries.values()]
        metadatas = [
            {"source": f"{category}.md", "heading": "增长", "category": category}
            for category in entries
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "index.json"
            _write_index(path, documents, metadatas)
            retriever_instance = RAGRetriever(index_path=path)
            for role in _role_ids():
                hits = retriever_instance.search("增长", role_code=role, limit=4)
                self.assertTrue(hits, role)
                categories = {hit.category for hit in hits}
                self.assertTrue(
                    categories & ROLE_CATEGORY_PREFERENCE[role],
                    f"{role} 未拿到偏好类别，实际 {sorted(categories)}",
                )

    def test_roles_do_not_all_return_identical_slices(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            retriever_instance = RAGRetriever(index_path=_repo_knowledge_index(tmpdir))
            queries = [
                "留存 指标 基准 数据",
                "用户 访谈 研究",
                "流程 复盘 协作",
                "功能 优先级 排序",
            ]
            signatures = set()
            for role in _role_ids():
                signature: list[str] = []
                for query in queries:
                    hits = retriever_instance.search(query, role_code=role, limit=4)
                    self.assertEqual(len(hits), 4, role)
                    signature.extend(sorted(hit.category for hit in hits))
                signatures.add(tuple(signature))
            self.assertGreaterEqual(len(signatures), 5, "不同角色仍返回同一套切片")

    def test_health_reports_role_preference_gaps(self) -> None:
        report = health()
        self.assertIn("role_preference_gaps", report)
        self.assertIn("role_preference_coverage", report)
        self.assertGreaterEqual(len(report["role_preference_gaps"]), 1)


class H3ProvenanceTests(unittest.TestCase):
    """H3：知识库 10 篇 md 无出处仍无条件注入审计上下文。"""

    def test_saas_metrics_is_marked_unverified(self) -> None:
        documents, metadatas = iter_knowledge_documents()
        metrics = [m for m in metadatas if m.get("source") == "saas_metrics.md"]
        self.assertTrue(metrics, "缺少 benchmarks/saas_metrics.md 切片")
        self.assertEqual({m.get("provenance") for m in metrics}, {"unverified"})

    def test_unverified_slices_are_filtered_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            retriever_instance = RAGRetriever(index_path=_repo_knowledge_index(tmpdir))
            hits = retriever_instance.search("留存 指标 基准 数据", limit=6)
            self.assertTrue(hits, "查询应有可用（有出处）的命中")
            self.assertNotIn("benchmarks", {hit.category for hit in hits})
            self.assertFalse(any(hit.provenance in PROVENANCE_BLOCKED for hit in hits))
            self.assertGreater(retriever_instance.health()["last_search_filtered_unverified"], 0)

    def test_unverified_slices_opt_in_are_returned_with_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            retriever_instance = RAGRetriever(index_path=_repo_knowledge_index(tmpdir))
            hits = retriever_instance.search(
                "留存 指标 基准 数据", limit=6, allow_unverified=True
            )
            unverified = [hit for hit in hits if hit.provenance == "unverified"]
            self.assertTrue(unverified)
            self.assertTrue(all(isinstance(hit, RetrievalHit) for hit in unverified))
            self.assertIn("saas_metrics.md", {hit.source_uri.split("/")[-1] for hit in unverified})

    def test_hit_carries_provenance_field(self) -> None:
        self.assertIn("provenance", RetrievalHit.model_fields)
        self.assertEqual(RetrievalHit.model_fields["provenance"].default, "")

    def test_documents_without_frontmatter_stay_searchable(self) -> None:
        # 旧语料没有 provenance 元数据 → 视为 unknown，不做过滤（向后兼容）
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "index.json"
            _write_index(
                path,
                ["留存 指标 与 基准 数据 的 历史 记录。"],
                [{"source": "legacy.md", "heading": "留存", "category": "benchmarks"}],
            )
            retriever_instance = RAGRetriever(index_path=path)
            hits = retriever_instance.search("留存 指标", limit=4)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].provenance, "unknown")

    def test_frontmatter_metadata_flows_into_index(self) -> None:
        documents, metadatas = iter_knowledge_documents()
        by_source = {m["source"]: m for m in metadatas}
        letterpress = by_source.get("heuristic_evaluation.md")
        self.assertIsNotNone(letterpress)
        assert letterpress is not None
        self.assertEqual(letterpress.get("provenance"), "secondary")
        self.assertEqual(letterpress.get("source_uri"), "https://www.nngroup.com/articles/ten-usability-heuristics/")
        self.assertEqual(letterpress.get("source_date"), "1994-04-24")
        self.assertTrue(letterpress.get("source_uri"))
        self.assertEqual(len(letterpress.get("content_hash", "")), 64)

    def test_build_index_records_stats_and_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "knowledge_base.json"
            with mock.patch.object(index_builder, "INDEX_PATH", target):
                chunks = index_builder.build_index()
            self.assertGreater(chunks, 50)
            stats = index_builder.last_build_stats()
            self.assertEqual(stats["error"], None)
            self.assertEqual(stats["files_without_frontmatter"], [])
            self.assertEqual(stats["provenance"].get("unverified"), 6)
            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(payload["index_version"], index_builder.INDEX_SCHEMA_VERSION)
            self.assertEqual(len(payload["documents"]), chunks)
            self.assertEqual(len(payload["metadatas"]), chunks)


class HealthSignalTests(unittest.TestCase):
    """P2-3 顺手项：RAG 静默降级 → 暴露 health 字段且不改现有接口。"""

    def test_healthy_index_reports_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            report = RAGRetriever(index_path=_repo_knowledge_index(tmpdir)).health()
        self.assertEqual(report["status"], "ok")
        self.assertFalse(report["degraded"])
        self.assertGreater(report["chunks"], 50)
        self.assertIn("provenance", report)
        self.assertIn("categories", report)
        self.assertIn(report["provenance"].get("unverified"), (0, 6))

    def test_broken_index_reports_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            retriever_instance = RAGRetriever(index_path=path)
            retriever_instance.search("留存")
            report = retriever_instance.health()
        self.assertEqual(report["status"], "degraded")
        self.assertTrue(report["degraded_reasons"])
        self.assertIn("index_unreadable", report["degraded_reasons"][0])
        self.assertIsNotNone(report["last_error"])

    def test_missing_index_reports_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            retriever_instance = RAGRetriever(index_path=Path(tmpdir) / "missing.json")
            retriever_instance.search("留存")
            report = retriever_instance.health()
        self.assertTrue(any("index_missing" in reason for reason in report["degraded_reasons"]))

    def test_existing_constructor_and_search_signature_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            retriever_instance = RAGRetriever(index_path=_repo_knowledge_index(tmpdir))
            hits = retriever_instance.search("流程 复盘", role_code="qa", limit=2)
        self.assertEqual(len(hits), 2)
        self.assertIsInstance(hits[0], RetrievalHit)


class H4AssetManifestTests(unittest.TestCase):
    """H4：v24 五图无 MANIFEST、CC BY 未署名、零引用素材公开。"""

    def test_v24_manifest_covers_every_v24_image(self) -> None:
        v24_dir = PUBLIC_DIR / "media" / "v24"
        manifest_path = v24_dir / "MANIFEST.json"
        self.assertTrue(manifest_path.is_file(), "v24 缺少 MANIFEST.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        items = manifest["items"]
        covered = {item["file"] for item in items}
        actual = {path.name for path in v24_dir.glob("*.jpg")}
        self.assertEqual(covered, actual)

        for item in items:
            path = v24_dir / item["file"]
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(item["sha256"], sha, item["file"])
            self.assertEqual(item["bytes"], path.stat().st_size)
            self.assertTrue(item["license"], item["file"])
            self.assertEqual(item["usage"], "in-use")
            self.assertTrue(item["refs"], item["file"])

    def test_attribution_covers_cc_by_assets(self) -> None:
        attribution = (PUBLIC_DIR / "ATTRIBUTION.md").read_text(encoding="utf-8")
        self.assertIn("CC BY 3.0", attribution)
        self.assertIn("VIGNERON", attribution)
        self.assertIn("doc-letterpress.webp", attribution)
        self.assertIn("CC BY-SA", attribution)
        self.assertIn("creativecommons.org", attribution)

    def test_removed_assets_are_gone_and_recorded(self) -> None:
        self.assertFalse((PUBLIC_DIR / "media" / "v22").exists())
        for name in ("bg-a.jpg", "bg-b.jpg", "bg-c.jpg"):
            self.assertFalse((PUBLIC_DIR / "media" / "v24" / name).exists(), name)
        root = json.loads((PUBLIC_DIR / "media" / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(len(root["removed"]), 8)
        self.assertTrue(all("sha256" in entry for entry in root["removed"]))
        self.assertIn("ATTRIBUTION.md", root["attribution"])

    def test_v19_assets_are_marked_unused(self) -> None:
        manifest = json.loads((PUBLIC_DIR / "media" / "v19" / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["assets"]), 13)
        self.assertTrue(all(asset["usage"] == "unused" for asset in manifest["assets"]))


if __name__ == "__main__":
    unittest.main()
