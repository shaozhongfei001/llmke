"""中文兼容补丁：上游会把中文清空，这是"图没跑"的根因；补丁行为要能被单独验证。"""

from graph_engine_adapter.hipporag_compat import cjk_text_processing


def test_upstream_behaviour_would_erase_chinese():
    """复现上游规则，证明"空主谓"不是抽取问题而是清洗问题。"""
    import re
    upstream = re.sub("[^A-Za-z0-9 ]", " ", "产品甲 最高额度 8000万元".lower()).strip()
    assert upstream == "8000"          # 中文全没了，只剩数字


def test_patch_keeps_chinese_and_digits():
    out = cjk_text_processing("产品甲 最高额度 8000万元")
    assert "产品甲" in out and "最高额度" in out and "8000" in out
    assert "万元" in out                 # 单位也保留，否则账目对不上


def test_patch_still_normalizes_punctuation_and_case():
    out = cjk_text_processing("Product A：额度（万元）！")
    assert "：" not in out and "（" not in out and "！" not in out
    assert "product a" in out and "额度" in out and "万元" in out


def test_patch_handles_list_and_non_str():
    assert cjk_text_processing(["产品甲", 8000]) == ["产品甲", "8000"]


def test_patch_is_opt_in():
    """默认不能自行安装：不调用 install 时，模块里只有函数，没有副作用。"""
    import importlib
    mod = importlib.import_module("graph_engine_adapter.hipporag_compat")
    assert callable(mod.install_cjk_text_processing)
    # 导入本模块本身不应改变任何 hipporag 行为（hipporag 可能未安装，则跳过）
    assert mod.is_patched() in (None, False)


# ---------------------------------------------------------------- 增量 synonymy 边补丁
class _FakeStore:
    def __init__(self, rows):
        self.rows = {k: {"content": v} for k, v in rows.items()}

    def get_all_id_to_rows(self):
        return dict(self.rows)

    def get_embeddings(self, ids):
        return [[0.0] * 8 for _ in ids]


class _FakeGraph:
    """模拟 igraph 的 graph.vs 接口：attribute_names() + ['name'] + 'name' in vs。"""

    def __init__(self, names):
        self._names = list(names)
        self.vs = self

    def attribute_names(self):
        return ["name"]

    def __getitem__(self, key):
        if key == "name":
            return list(self._names)
        raise KeyError(key)

    def __contains__(self, key):
        return key == "name"


class _FakeCfg:
    synonymy_edge_topk = 5
    synonymy_edge_sim_threshold = 0.5
    synonymy_edge_query_batch_size = 16
    synonymy_edge_key_batch_size = 16


class _FakeHippo:
    def __init__(self, entity_rows, graph_names, knn_result):
        self.entity_embedding_store = _FakeStore(entity_rows)
        self.graph = _FakeGraph(graph_names)
        self.global_config = _FakeCfg()
        self.node_to_node_stats = {}
        self.entity_id_to_row = None
        self._knn_result = knn_result


def test_incremental_synonymy_edges_queries_only_new_entities(monkeypatch):
    """T-W0-A2 补丁：KNN 的 query 集收窄为「图里还没有的新实体」，key 保持全量。"""
    from graph_engine_adapter.hipporag_compat import incremental_add_synonymy_edges

    captured = {}

    def fake_knn(query_ids, key_ids, **kw):
        captured["query_ids"] = query_ids
        captured["key_ids"] = key_ids
        return {q: ([], []) for q in query_ids}

    monkeypatch.setattr("hipporag.utils.embed_utils.retrieve_knn", fake_knn)
    hp = _FakeHippo(
        entity_rows={"entity-e1": "已有实体甲", "entity-e2": "已有实体乙",
                     "entity-e3": "新实体丙"},
        graph_names=["entity-e1", "entity-e2", "chunk-c1"],   # e3 不在图里 → 新实体
        knn_result={})
    incremental_add_synonymy_edges(hp)
    assert captured["query_ids"] == ["entity-e3"], "只应对新实体做 KNN"
    assert set(captured["key_ids"]) == {"entity-e1", "entity-e2", "entity-e3"}, \
        "key 集应保持全量（新实体也要能与新实体互连）"


def test_incremental_synonymy_edges_adds_both_directions(monkeypatch):
    """补丁：双向加边，保证 synonymy 边对称（上游靠全量对称遍历天然对称）。"""
    from graph_engine_adapter.hipporag_compat import incremental_add_synonymy_edges

    def fake_knn(query_ids, key_ids, **kw):
        # 新实体 e3 的最近邻是 e1（score 0.9），e1 是旧实体
        return {q: ([["entity-e1"], [0.9]] if q == "entity-e3" else [[], []])
                for q in query_ids}

    monkeypatch.setattr("hipporag.utils.embed_utils.retrieve_knn", fake_knn)
    # 用字母数字 > 2 的实体，避免被上游「len(字母数字)>2」过滤跳过（中文实体会被滤掉）
    hp = _FakeHippo(
        entity_rows={"entity-e1": "Credit Rating", "entity-e3": "Loan Amount"},
        graph_names=["entity-e1", "chunk-c1"],
        knn_result={})
    incremental_add_synonymy_edges(hp)
    assert ("entity-e3", "entity-e1") in hp.node_to_node_stats
    assert ("entity-e1", "entity-e3") in hp.node_to_node_stats, "必须补反向边（旧实体→新实体）"


def test_incremental_synonymy_edges_skips_when_no_new_entities(monkeypatch):
    """补丁：无新实体时跳过 KNN（全量重建后再次增量空跑不浪费）。"""
    from graph_engine_adapter.hipporag_compat import incremental_add_synonymy_edges

    called = {"n": 0}

    def fake_knn(*a, **kw):
        called["n"] += 1
        return {}

    monkeypatch.setattr("hipporag.utils.embed_utils.retrieve_knn", fake_knn)
    hp = _FakeHippo(
        entity_rows={"entity-e1": "已有实体甲", "entity-e2": "已有实体乙"},
        graph_names=["entity-e1", "entity-e2", "chunk-c1"],   # 全部实体都已在图里
        knn_result={})
    incremental_add_synonymy_edges(hp)
    assert called["n"] == 0, "无新实体不应触发 KNN"


def test_incremental_synonymy_edges_first_build_degrades_to_full(monkeypatch):
    """补丁：首次全量 index 时图尚无节点，new 集 == 全量集，自然退化为全量 KNN。"""
    from graph_engine_adapter.hipporag_compat import incremental_add_synonymy_edges

    captured = {}

    def fake_knn(query_ids, key_ids, **kw):
        captured["query_ids"] = list(query_ids)
        return {q: ([], []) for q in query_ids}

    monkeypatch.setattr("hipporag.utils.embed_utils.retrieve_knn", fake_knn)
    hp = _FakeHippo(
        entity_rows={"entity-e1": "实体甲", "entity-e2": "实体乙"},
        graph_names=["chunk-c1"],   # 图里只有 chunk 节点，实体都还没进图
        knn_result={})
    incremental_add_synonymy_edges(hp)
    assert set(captured["query_ids"]) == {"entity-e1", "entity-e2"}, \
        "首次构建：所有实体都是「新实体」，等价原全量实现"
