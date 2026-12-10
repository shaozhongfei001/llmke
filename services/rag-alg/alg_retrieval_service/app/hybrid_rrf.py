"""三路(dense/lexical/graph) RRF 融合（纯函数，无 IO/副作用，可独立单测）。

从 multiple_retrieval 抽出，避免测试 import 触发 nacos 等运行态依赖。

RRF 只用名次、无需跨路归一化；去重按平台 pk（HR-06），不按 page_content 精确字符串
（同文异源不同 pk 不去重、改内容同 pk 去重）。
"""

import hashlib

RRF_K = 60


def _rrf_key(doc) -> str:
    """RRF 去重键：优先 metadata.pk（整数，投影 _chunk_pk 产物），回落文本哈希。"""
    meta = getattr(doc, "metadata", None) or {}
    pk = meta.get("pk")
    if pk is not None and pk != "":
        return f"pk:{pk}"
    return "text:" + hashlib.sha256((doc.page_content or "").encode("utf-8")).hexdigest()


def rrf_fuse(ranked_lists, top_k=None):
    """多路召回按 RRF 融合（按 pk 去重）。

    ranked_lists: [[Document], ...]，每路内部已按分数降序。
    返回去重+名次融合后的 Document 列表（平手按去重键排序，保证可复现）。
    """
    scores = {}
    picked = {}
    for _idx, rows in enumerate(ranked_lists):
        for rank, doc in enumerate(rows or [], start=1):
            text = getattr(doc, "page_content", None)
            if not text:
                continue
            key = _rrf_key(doc)
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank)
            picked.setdefault(key, doc)
    ordered = sorted(scores, key=lambda k: (-scores[k], k))
    if top_k is not None:
        ordered = ordered[:top_k]
    return [picked[k] for k in ordered]
