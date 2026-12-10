"""三路 RRF 融合（T-W1-B1 线上切读）：按 pk 去重 + 名次融合。

用 langchain Document 直接测纯函数 hybrid_rrf，不 import multiple_retrieval（避免 nacos 副作用）。
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                 "services", "rag-alg", "alg_retrieval_service", "app"))

from langchain_core.documents import Document

from hybrid_rrf import rrf_fuse, _rrf_key


def doc(text, pk=None):
    return Document(page_content=text, metadata={"pk": pk} if pk is not None else {})


def test_rrf_fuse_dedups_by_pk():
    """HR-06：同 pk（改内容不换 id）去重，不按 page_content 精确字符串。"""
    a = [doc("旧内容", pk=111), doc("仅A", pk=201)]
    b = [doc("新内容", pk=111), doc("仅B", pk=202)]
    out = rrf_fuse([a, b], top_k=10)
    pks = [d.metadata.get("pk") for d in out]
    assert pks.count(111) == 1, "同 pk 应去重（即使文本不同）"
    assert len(out) == 3


def test_rrf_fuse_same_text_different_pk_not_merged():
    """HR-06：同文异源（不同 pk）不去重。"""
    a = [doc("同一段正文", pk=111)]
    b = [doc("同一段正文", pk=222)]
    out = rrf_fuse([a, b], top_k=5)
    assert len(out) == 2
    assert {d.metadata["pk"] for d in out} == {111, 222}


def test_rrf_fuse_prefers_doc_hit_by_multiple_channels():
    """被多路召回的文档分数更高，排前面（多路共识）。"""
    a = [doc("公共制度", pk=1), doc("仅A", pk=2)]
    b = [doc("仅B", pk=3), doc("公共制度", pk=1)]
    out = rrf_fuse([a, b], top_k=5)
    assert out[0].page_content == "公共制度"
    assert len(out) == 3


def test_rrf_fuse_falls_back_to_text_when_no_pk():
    """无 pk 时回落 page_content 哈希去重（向后兼容旧调用方）。"""
    a = [doc("同一段正文")]
    b = [doc("同一段正文")]
    out = rrf_fuse([a, b], top_k=5)
    assert len(out) == 1


def test_rrf_fuse_is_deterministic():
    """平手按去重键排序，融合结果可复现。"""
    a = [doc("甲", pk=1), doc("乙", pk=2)]
    b = [doc("乙", pk=2), doc("甲", pk=1)]
    one = rrf_fuse([a, b])
    two = rrf_fuse([a, b])
    assert [d.page_content for d in one] == [d.page_content for d in two]


def test_rrf_key_prefers_pk_over_text():
    a = doc("正文A", pk=999)
    b = doc("正文A", pk=999)
    assert _rrf_key(a) == _rrf_key(b) == "pk:999"
