"""HippoRAG 中文兼容补丁（**显式偏离上游**，必须记录，不许静默生效）。

上游事实：`hipporag 2.0.0a4` 的 `utils/misc_utils.py:54`

```python
def text_processing(text):
    return re.sub('[^A-Za-z0-9 ]', ' ', text.lower()).strip()
```

它把**所有非 ASCII 字符**替换成空格。中文三元组因此变成
`("", "", "5000")` 甚至 `("", "", "")`——实测 `fact_embedding_store` 18 行全是空主谓。
下游连锁反应：

1. 重排器看到的候选事实是空壳 → 返回 `{}` → `facts_after_rerank=0`；
2. 引擎按设计回退稠密 → `graph_calls=0`；
3. 即使重排成功，图上的实体也全是空串，PPR 没有意义。

所以"图没跑"的根因不是模型不听话，是**上游不支持中文**。

本模块提供一个**可选**补丁：保留 CJK 与全角字符，其余仍归一为空格。用法必须显式：

```python
from graph_engine_adapter.hipporag_compat import install_cjk_text_processing
install_cjk_text_processing()      # 在 import hipporag 之后、index 之前调用
```

不默认安装：默认路径必须与上游一致，否则"我们跑通了"会掩盖上游的真实缺陷。
"""

import re
from typing import Callable, Optional

# 只保留"汉字 + 字母数字"，中文标点/全角括号仍按上游思路清成空格：
# 实体名里混标点会让同一实体分裂成多个节点。
_CJK_RANGES = (
    "\u4e00-\u9fff"      # 基本汉字
    "\u3400-\u4dbf"      # 扩展 A
    "\uf900-\ufaff"      # 兼容汉字
)
_UPSTREAM_PATTERN = "[^A-Za-z0-9 ]"
_CJK_PATTERN = f"[^0-9A-Za-z{_CJK_RANGES} ]"


def cjk_text_processing(text):
    """与上游同构，但保留 CJK；连续空白折叠成一个空格。"""
    if isinstance(text, list):
        return [cjk_text_processing(t) for t in text]
    if not isinstance(text, str):
        text = str(text)
    out = re.sub(_CJK_PATTERN, " ", text.lower())
    return re.sub(r"\s+", " ", out).strip()


def install_cjk_text_processing() -> dict:
    """把补丁装到**两个**命名空间：定义处与 `HippoRAG.py` 的导入副本。

    只改定义处不生效——`HippoRAG.py` 用的是 `from ... import text_processing` 的名字副本。
    返回安装报告，便于在证据里记录"确实改了哪两个位置"。
    """
    import hipporag.utils.misc_utils as misc

    installed = []
    misc.text_processing = cjk_text_processing
    installed.append("hipporag.utils.misc_utils.text_processing")

    # 注意：`import hipporag.HippoRAG as X` 拿到的是**类**（包 __init__ 里重名导出），
    # 必须走 sys.modules 才能拿到真正用 `from ... import *` 的模块命名空间。
    import sys

    hp_mod = sys.modules.get("hipporag.HippoRAG")
    if hp_mod is not None and hasattr(hp_mod, "text_processing"):
        hp_mod.text_processing = cjk_text_processing
        installed.append("hipporag.HippoRAG.text_processing")

    return {"patched": installed, "pattern": _CJK_PATTERN,
            "upstream_pattern": _UPSTREAM_PATTERN,
            "note": "显式偏离上游：上游会清空全部中文事实"}


def is_patched() -> Optional[bool]:
    """True/False=已装/未装；None=环境里没有 hipporag。"""
    import sys

    hp_mod = sys.modules.get("hipporag.HippoRAG")
    if hp_mod is None:
        return None
    fn: Optional[Callable] = getattr(hp_mod, "text_processing", None)
    return fn is cjk_text_processing


def incremental_add_synonymy_edges(self):
    """增量 synonymy 边：只对**新实体**做 KNN（新实体 vs 全量实体），双向加边。

    T-W0-A2 实测：上游 `add_synonymy_edges` 的 docstring 声称"只在新插入短语节点与全量
    节点间建边以降低增量成本"，但实现却是 `query_ids == key_ids == 全量实体` 的 O(N²)
    暴力 KNN——增量 1 个新实体也不省。这是"增量图更新"缺失的那一半。

    本补丁把 KNN 的 query 集收窄为「图里还没有的新实体」，key 集保持全量：
    - 新实体 × 全量实体 = O(M·N)（M=新增实体数），小增量大库时收益显著；
    - 双向加边（(新,邻) + (邻,新)），保证 synonymy 边对称——上游靠"全量对称遍历"
      天然对称，增量只遍历新实体就必须显式补反向边，否则旧实体 → 新实体的边缺失。

    正确性：`add_fact_edges`/`add_passage_edges` 本就只处理新 chunk，`add_new_nodes`/
    `add_new_edges` 本就增量追加，所以图构建链路里唯一全量的是 synonymy KNN；把这一环
    改增量后，整条「增量抽取 + 增量图更新」闭环。
    """
    import logging
    import re

    from hipporag.utils.embed_utils import retrieve_knn

    logger = logging.getLogger("hipporag.HippoRAG")

    self.entity_id_to_row = self.entity_embedding_store.get_all_id_to_rows()
    all_entity_keys = list(self.entity_id_to_row.keys())

    if "name" in self.graph.vs.attribute_names():
        existing_nodes = set(self.graph.vs["name"])
    else:
        existing_nodes = set()
    new_entity_keys = [k for k in all_entity_keys if k not in existing_nodes]

    if not new_entity_keys:
        logger.info("No new phrase nodes; skip synonymy KNN (incremental).")
        return

    logger.info(f"Incremental synonymy KNN: {len(new_entity_keys)} new / "
                f"{len(all_entity_keys)} total phrase nodes.")

    new_embs = self.entity_embedding_store.get_embeddings(new_entity_keys)
    all_embs = self.entity_embedding_store.get_embeddings(all_entity_keys)
    query_node_key2knn_node_keys = retrieve_knn(
        query_ids=new_entity_keys,
        key_ids=all_entity_keys,
        query_vecs=new_embs,
        key_vecs=all_embs,
        k=self.global_config.synonymy_edge_topk,
        query_batch_size=self.global_config.synonymy_edge_query_batch_size,
        key_batch_size=self.global_config.synonymy_edge_key_batch_size)

    for node_key in new_entity_keys:
        entity = self.entity_id_to_row[node_key]["content"]
        if len(re.sub("[^A-Za-z0-9]", "", entity)) <= 2:
            continue
        nns = query_node_key2knn_node_keys[node_key]
        num_nns = 0
        for nn, score in zip(nns[0], nns[1]):
            if score < self.global_config.synonymy_edge_sim_threshold or num_nns > 100:
                break
            nn_phrase = self.entity_id_to_row[nn]["content"]
            if nn != node_key and nn_phrase != "":
                self.node_to_node_stats[(node_key, nn)] = score
                self.node_to_node_stats[(nn, node_key)] = score  # 双向，保证对称
                num_nns += 1


def install_incremental_synonymy_edges() -> dict:
    """把增量 synonymy 边补丁装到 `HippoRAG` 类（**显式偏离上游**，需记录）。

    注意：`import hipporag.HippoRAG as X` 拿到的是**类**（包 __init__ 里重名导出），
    必须走 sys.modules 才能拿到真正的模块命名空间（与 cjk 补丁同因）。
    """
    import sys

    hp_mod = sys.modules.get("hipporag.HippoRAG")
    if hp_mod is None or not hasattr(hp_mod, "HippoRAG"):
        # 尚未 import；此时 monkeypatch 无意义，等引擎实例化时（已 import）再装
        return {"patched": [], "note": "hipporag.HippoRAG 尚未加载，跳过"}
    hp_mod.HippoRAG.add_synonymy_edges = incremental_add_synonymy_edges
    return {"patched": ["hipporag.HippoRAG.HippoRAG.add_synonymy_edges"],
            "note": "显式偏离上游：synonymy KNN 从全量 O(N²) 改为增量 O(M·N)，双向加边"}
