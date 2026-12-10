"""跨范围合并检索：RRF 融合 + fail-closed 的范围解析。

重点不是"能合并"，而是三条容易被写错的判据：
1. 分数不可比，只能靠名次融合；
2. 同一内容出现在多个范围时要去重并加分，而不是返回两遍；
3. 范围查不到必须跳过并记录，全部查不到就拒绝——绝不回退全量索引。
"""

from graph_engine_adapter import merged, partition


def hit(text, file_id="f1"):
    return {"text": text, "sources": [{"file_id": file_id}]}


class FakeRetriever:
    def __init__(self, hits):
        self._hits = hits
        self.calls = []

    def retrieve(self, query, top_k=5):
        self.calls.append((query, top_k))
        return {"hits": self._hits[:top_k]}


def setup_root(tmp_path, scopes):
    entries = {}
    for scope in scopes:
        snap = tmp_path / scope
        snap.mkdir()
        entries[scope] = {"snapshot": str(snap)}
    partition.write_manifest(str(tmp_path), entries)
    return str(tmp_path)


def test_rrf_prefers_document_hit_by_multiple_scopes():
    a = [hit("公共制度"), hit("仅A的内部通知")]
    b = [hit("仅B的台账"), hit("公共制度")]
    out = merged.rrf_merge([a, b], top_k=3)
    assert out[0]["text"] == "公共制度"          # 被两路召回 → 分数最高
    assert out[0]["scopes_hit"] == [0, 1]
    assert len(out) == 3                          # 去重后 3 条，不是 4 条


def test_rrf_is_deterministic_on_ties():
    a = [hit("甲"), hit("乙")]
    b = [hit("乙"), hit("甲")]
    first = merged.rrf_merge([a, b])
    second = merged.rrf_merge([a, b])
    assert [x["text"] for x in first] == [x["text"] for x in second]


def test_retrieve_merged_uses_each_scope_and_reports(tmp_path):
    root = setup_root(tmp_path, ["dept-a", "dept-b"])
    a = FakeRetriever([hit("A内容"), hit("公共")])
    b = FakeRetriever([hit("B内容"), hit("公共")])
    out = merged.retrieve_merged(["dept-a", "dept-b"], root=root,
                                 loader=lambda snap: a if "dept-a" in snap else b,
                                 query="制度", top_k=3)
    assert out["reason"] == "MERGED"
    assert sorted(out["scopes_used"]) == ["dept-a", "dept-b"]
    assert out["hits"][0]["text"] == "公共"
    assert out["per_scope"] == 2


def test_missing_scope_is_skipped_and_recorded(tmp_path):
    root = setup_root(tmp_path, ["dept-a"])
    out = merged.retrieve_merged(["dept-a", "dept-z"], root=root,
                                 loader=lambda snap: FakeRetriever([hit("A内容")]),
                                 query="制度")
    assert out["scopes_missing"] == ["dept-z"]
    assert out["scopes_used"] == ["dept-a"]
    assert out["hit_count"] == 1


def test_no_resolvable_scope_is_fail_closed(tmp_path):
    root = setup_root(tmp_path, ["dept-a"])
    out = merged.retrieve_merged(["dept-z"], root=root,
                                 loader=lambda snap: FakeRetriever([hit("不该出现")]),
                                 query="制度")
    assert out["hits"] == [] and out["passed"] is False
    assert out["reason"] == "NO_RESOLVABLE_SCOPE"


def test_retriever_error_does_not_kill_other_scopes(tmp_path):
    root = setup_root(tmp_path, ["dept-a", "dept-b"])

    def loader(snap):
        if "dept-a" in snap:
            raise RuntimeError("engine down")
        return FakeRetriever([hit("B内容")])

    out = merged.retrieve_merged(["dept-a", "dept-b"], root=root, loader=loader, query="制度")
    assert out["errors"] and out["errors"][0]["scope"] == "dept-a"
    assert out["hit_count"] == 1 and out["scopes_used"] == ["dept-b"]


def test_empty_scope_list_is_rejected():
    out = merged.retrieve_merged([], root="/nonexistent", loader=lambda s: None, query="q")
    assert out["reason"] == "NO_SCOPE_GIVEN" and out["passed"] is False


# ---------------------------------------------------------------- T-W1-B1 RRF by pk（HR-06）
def test_rrf_dedup_by_pk_not_text():
    """HR-06：同文异源（不同 pk）不去重——按 pk 去重而非文本精确匹配。"""
    a = [{"text": "同一段正文", "pk": 111}]
    b = [{"text": "同一段正文", "pk": 222}]
    out = merged.rrf_merge([a, b], top_k=5)
    assert len(out) == 2, "同文异源（不同 pk）不得被文本去重吞掉"
    assert {h["pk"] for h in out} == {111, 222}


def test_rrf_same_pk_dedups_even_if_text_differs():
    """T-W0-A3 稳定 pk：同 pk（改内容不换 id）去重。"""
    a = [{"text": "旧内容", "pk": 111}]
    b = [{"text": "新内容", "pk": 111}]
    out = merged.rrf_merge([a, b], top_k=5)
    assert len(out) == 1, "同 pk 应去重（即使文本不同）"


def test_rrf_falls_back_to_text_when_no_pk():
    """无 pk 时回落文本 sha256 去重（向后兼容旧调用方）。"""
    a = [hit("同一段正文")]
    b = [hit("同一段正文")]
    out = merged.rrf_merge([a, b], top_k=5)
    assert len(out) == 1


def test_rrf_pk_from_metadata_is_used():
    """pk 也可能在 metadata.pk（es/milvus 载荷形状）。"""
    a = [{"text": "正文", "metadata": {"pk": 999}}]
    b = [{"text": "正文", "metadata": {"pk": 999}}]
    out = merged.rrf_merge([a, b], top_k=5)
    assert len(out) == 1


# ---------------------------------------------------------------- T-W1-B1 三路并行接入主查询
def test_multi_channel_marks_search_type_and_dedups_by_pk():
    """三路（es/milvus/graph）都出结果且带 search_type；同 pk 不重复。"""
    channels = {
        "es": lambda q, k: [{"text": "公共制度", "pk": 111}, {"text": "es独有", "pk": 201}],
        "milvus": lambda q, k: [{"text": "公共制度", "pk": 111}, {"text": "milvus独有", "pk": 202}],
        "graph": lambda q, k: [{"text": "图特有", "pk": 303}],
    }
    out = merged.retrieve_multi_channel(channels, query="制度", top_k=5)
    assert sorted(out["channels_used"]) == ["es", "graph", "milvus"]
    assert {h["search_type"] for h in out["hits"]} == {"es", "milvus", "graph"}
    pks = [h["pk"] for h in out["hits"]]
    assert pks.count(111) == 1, "同 pk 不得重复（es+milvus 都召回 pk=111）"
    assert out["hit_count"] == 4


def test_multi_channel_is_parallel_not_serial_append():
    """反例：三路必须并行，不能串行 append（串行会把三路延迟线性叠加）。"""
    import time

    def slow(q, k):
        time.sleep(0.2)
        return [{"text": "慢", "pk": 1}]

    channels = {f"c{i}": slow for i in range(3)}
    t0 = time.time()
    out = merged.retrieve_multi_channel(channels, query="q")
    dt = time.time() - t0
    # 三路并行：总耗时 ≈ 最慢一路(0.2s)；串行 append 会 ≈ 0.6s
    assert dt < 0.45, f"三路耗时 {dt:.2f}s 接近串行 append，疑似未并行"
    assert out["hit_count"] == 1  # 同 pk 去重


def test_multi_channel_error_does_not_kill_other_channels():
    """单路失败不影响其它路，记录 errors 继续融合。"""
    def boom(q, k):
        raise RuntimeError("es down")

    channels = {"es": boom,
                "milvus": lambda q, k: [{"text": "能查到的", "pk": 1}]}
    out = merged.retrieve_multi_channel(channels, query="q")
    assert out["errors"] and out["errors"][0]["channel"] == "es"
    assert out["hit_count"] == 1 and out["channels_used"] == ["milvus"]
    assert out["passed"] is True
