"""P2-2 EvidenceStore 冲突检测测试（M11 四支 + K 验收项）。

覆盖：同 (operation_id, kind) + content_sha256 同 → 幂等；不同 → 抛
EvidenceConflictError；新写入缺 content_sha256 → 拒绝；历史行缺 → 保持现状；
summary/parent_evidence_ids 不参与内容哈希。
"""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from agent.evidence_store import EvidenceConflictError, EvidenceStore, canonical_json


def _content_hash(data: dict) -> str:
    excluded = {k: v for k, v in data.items()
                if k not in ("summary", "parent_evidence_ids")}
    return hashlib.sha256(canonical_json(excluded).encode("utf-8")).hexdigest()


def _make_item(op_id="op1", kind="analysis_run", **extra):
    d = {"operation_id": op_id, "kind": kind, "detail": "some data"}
    d.update(extra)
    d["content_sha256"] = _content_hash(d)
    return d


class TestConflictDetection(unittest.TestCase):
    def test_same_content_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            item = _make_item()
            r1 = store.append(item)
            r2 = store.append(item)
            self.assertEqual(r1["evidence_id"], r2["evidence_id"])

    def test_different_content_raises_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            item1 = _make_item(detail="data A")
            item2 = _make_item(detail="data B")
            store.append(item1)
            with self.assertRaises(EvidenceConflictError) as ctx:
                store.append(item2)
            self.assertEqual(ctx.exception.operation_id, "op1")
            self.assertEqual(ctx.exception.kind, "analysis_run")

    def test_new_item_missing_content_sha256_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            item = _make_item()
            store.append(item)
            bad = {"operation_id": "op1", "kind": "analysis_run", "detail": "x"}
            with self.assertRaises(ValueError):
                store.append(bad)

    def test_legacy_row_no_hash_returns_existing(self):
        """历史行缺 content_sha256 → 保持现状返回既有行 + audit。"""
        with tempfile.TemporaryDirectory() as td:
            audits = []
            store = EvidenceStore(Path(td) / "ev.jsonl",
                                  audit_fn=lambda ev, data: audits.append((ev, data)))
            legacy = {"operation_id": "op1", "kind": "analysis_run", "detail": "old"}
            r1 = store.append(legacy)
            item_with_hash = _make_item(detail="new data")
            r2 = store.append(item_with_hash)
            self.assertEqual(r1["evidence_id"], r2["evidence_id"])
            # M-3：audit 记 evidence_legacy_no_hash
            self.assertTrue(any(a[0] == "evidence_legacy_no_hash" for a in audits))

    def test_legacy_audit_includes_op_id_and_kind(self):
        with tempfile.TemporaryDirectory() as td:
            audits = []
            store = EvidenceStore(Path(td) / "ev.jsonl",
                                  audit_fn=lambda ev, data: audits.append((ev, data)))
            store.append({"operation_id": "opX", "kind": "k", "detail": "x"})
            store.append(_make_item(op_id="opX", kind="k"))
            self.assertEqual(len(audits), 1)
            self.assertEqual(audits[0][0], "evidence_legacy_no_hash")
            self.assertEqual(audits[0][1]["operation_id"], "opX")
            self.assertEqual(audits[0][1]["kind"], "k")

    def test_conflict_error_fields(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            store.append(_make_item(detail="A"))
            try:
                store.append(_make_item(detail="B"))
                self.fail("should raise")
            except EvidenceConflictError as e:
                self.assertEqual(e.operation_id, "op1")
                self.assertEqual(e.kind, "analysis_run")
                self.assertTrue(e.existing_sha256)
                self.assertTrue(e.incoming_sha256)
                self.assertNotEqual(e.existing_sha256, e.incoming_sha256)


class TestSummaryNotInHash(unittest.TestCase):
    def test_summary_change_no_conflict(self):
        """summary 变化不触发冲突（不参与内容哈希）。"""
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            item1 = _make_item(summary="original")
            item2 = _make_item(summary="changed")
            r1 = store.append(item1)
            r = store.append(item2)
            self.assertEqual(r["evidence_id"], r1["evidence_id"])

    def test_parent_ids_change_no_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            item1 = _make_item(parent_evidence_ids=["a"])
            item2 = _make_item(parent_evidence_ids=["b"])
            r1 = store.append(item1)
            r = store.append(item2)
            self.assertEqual(r["evidence_id"], r1["evidence_id"])


class TestExistingBehaviorUnchanged(unittest.TestCase):
    def test_first_append_no_op_id(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            item = {"detail": "no op id"}
            r = store.append(item)
            self.assertIn("evidence_id", r)

    def test_different_kinds_not_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            store = EvidenceStore(Path(td) / "ev.jsonl")
            r1 = store.append(_make_item(kind="analysis_run"))
            r2 = store.append(_make_item(kind="analysis_node_error"))
            self.assertNotEqual(r1["evidence_id"], r2["evidence_id"])


if __name__ == "__main__":
    unittest.main()
