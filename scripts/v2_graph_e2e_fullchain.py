#!/usr/bin/env python3
"""图谱端到端全链路验证：真实解析产物 → 投影 → 图构建 → 检索。

链路：
  1. 解析环节：读 artifact-store 里的真实 parse_artifact（doc2md 产物），验证结构一致性；
  2. 投影环节：projection.project(snapshot) 产出 chunks（含平台 pk + content_hash + locator）；
  3. 构建环节：chunks → HippoRAG index（真实 LLM 18092 OpenIE + embedding 18090）；
  4. 检索环节：query → 图检索 → 命中块，回指平台 pk + file_id。

退出码：0 全部断言通过；1 断言失败；2 环境/数据缺失。
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "services/rag-alg/index_data_service"))

from rag_projection import projection as P  # noqa: E402

ARTIFACTS_DIR = "/home/szf/data/dev/llmke-runtime/shadow-backup/artifact-store/artifacts"

# 每条查询应对应命中的关键词（验证检索相关性）
QUERIES = [
    ("星港贷BBB档定价是多少", "星港贷"),
    ("星云贷CCC档定价是多少", "星云贷"),
    ("星航贷AAA档定价是多少", "星航贷"),
    ("星河贷DDD档定价是多少", "星河贷"),
]


def parse_artifacts(artifact_dirs):
    """解析环节：读真实 parse_artifact，验证结构一致性。返回 [(file_id, text, ir, artifact_id)]。"""
    items = []
    for i, ad in enumerate(sorted(artifact_dirs)):
        file_id = str(1000 + i)  # 模拟平台 file_id（投影只需结构种子）
        artifact = json.loads(open(os.path.join(ad, "artifact.json"), encoding="utf-8").read())
        text_path = os.path.join(ad, "parsed_text.md")
        text = open(text_path, encoding="utf-8").read()
        ir_path = os.path.join(ad, "document_ir.json")
        ir = json.loads(open(ir_path, encoding="utf-8").read()) if os.path.isfile(ir_path) else None
        # 结构一致性：content_uid 一致 + parsed_text sha 匹配清单
        assert artifact.get("content_uid") == (ir or {}).get("content_uid"), f"{ad}: content_uid 不一致"
        recorded = next((p["sha256"] for p in artifact.get("parts", [])
                         if p.get("role") == "parsed_text"), None)
        assert recorded == hashlib.sha256(text.encode()).hexdigest(), f"{ad}: parsed_text 哈希不匹配"
        items.append((file_id, text, ir, artifact.get("artifact_id")))
    return items


def project_all(items):
    """投影环节：每个 artifact → chunks（含平台 pk + content_hash + locator）。"""
    chunks = []
    tmp_root = tempfile.mkdtemp(prefix="e2e-fullchain-")
    for file_id, text, ir, artifact_id in items:
        ad = os.path.join(tmp_root, artifact_id)
        os.makedirs(ad, exist_ok=True)
        json.dump({"artifact_id": artifact_id,
                   "content_uid": (ir or {}).get("content_uid", "0" * 64),
                   "schema_version": "llmke-parse-artifact/2.0",
                   "parts": [{"role": "parsed_text", "relative_path": "parsed_text.md",
                              "sha256": hashlib.sha256(text.encode()).hexdigest(),
                              "size_bytes": len(text.encode())}]},
                  open(os.path.join(ad, "artifact.json"), "w"), ensure_ascii=False)
        open(os.path.join(ad, "parsed_text.md"), "w", encoding="utf-8").write(text)
        if ir is not None:
            json.dump(ir, open(os.path.join(ad, "document_ir.json"), "w"), ensure_ascii=False)
        policy = P.ProjectionPolicy(index_name="kb_9", file_id=file_id,
                                    chunk_chars=500, overlap_chars=0)
        result = P.project(ad, policy, mode="snapshot")
        assert result.status == "READY", f"{file_id}: 投影状态 {result.status}"
        for c in result.chunks:
            chunks.append({"text": c["text"], "pk": c["pk"], "file_id": file_id,
                           "locator": c.get("locator"), "content_hash": c.get("content_hash"),
                           "artifact_id": artifact_id})
    shutil.rmtree(tmp_root, ignore_errors=True)
    return chunks


def build_graph(chunks, save_dir, llm, embed):
    """构建环节：chunks → HippoRAG index。返回引擎。"""
    from graph_engine_adapter.engine_hipporag import HippoRAGEngine
    eng = HippoRAGEngine(save_dir=save_dir, llm_base_url=llm, embedding_base_url=embed)
    eng.build([c["text"] for c in chunks])
    return eng


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default=ARTIFACTS_DIR)
    ap.add_argument("--save-dir", default="/tmp/e2e-fullchain")
    ap.add_argument("--llm", default=os.environ.get("LLMKE_V2_LLM_BASE_URL",
                                                    "http://127.0.0.1:18092/v1"))
    ap.add_argument("--embed", default=os.environ.get("LLMKE_V2_EMBED_BASE_URL",
                                                      "http://127.0.0.1:18090/v1"))
    ap.add_argument("--out", default=None, help="JSON 结果写到文件（避免 hipporag print 污染 stdout）")
    args = ap.parse_args()

    artifact_dirs = sorted(glob.glob(os.path.join(args.artifacts, "*")))
    if not artifact_dirs:
        print(json.dumps({"status": "NO_ARTIFACTS"}, ensure_ascii=False))
        return 2

    try:
        # 1. 解析
        items = parse_artifacts(artifact_dirs)
        # 2. 投影
        chunks = project_all(items)
        # 3. 构建
        eng = build_graph(chunks, args.save_dir, args.llm, args.embed)
        hp = eng.hp
        graph = getattr(hp, "graph", None)
        v = graph.vcount() if graph is not None else 0
        e = graph.ecount() if graph is not None else 0
        entities = len(hp.entity_embedding_store.get_all_id_to_rows())
        facts = len(hp.fact_embedding_store.get_all_id_to_rows())
        # 4. 检索
        text_to_chunk = {c["text"]: c for c in chunks}
        results, problems = [], []
        for query, kw in QUERIES:
            docs = list(eng.retrieve(query, top_k=5).get("docs") or [])
            hits = []
            for d in docs:
                ch = text_to_chunk.get(d)
                hits.append({"text": d[:30], "pk": ch["pk"] if ch else None,
                             "file_id": ch["file_id"] if ch else None})
            if not hits:
                problems.append(f"query='{query}' 无命中")
            elif not any(h["pk"] is not None for h in hits):
                problems.append(f"query='{query}' 命中无法回指 pk")
            elif not any(kw in (h["text"] or "") for h in hits):
                problems.append(f"query='{query}' 命中不含关键词 '{kw}'")
            results.append({"query": query, "keyword": kw, "hits": hits})

        report = {
            "status": "FAILED" if problems else "PASS",
            "parse": {"artifacts": len(items),
                      "blocks": sum(len((i[2] or {}).get("blocks", [])) for i in items)},
            "projection": {"chunks": len(chunks),
                           "all_have_pk": all(c["pk"] is not None for c in chunks),
                           "all_have_content_hash": all(c.get("content_hash") for c in chunks)},
            "build": {"V": v, "E": e, "entities": entities, "facts": facts},
            "retrieval": results,
            "problems": problems,
        }
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            open(args.out, "w", encoding="utf-8").write(payload + "\n")
        print(payload)
        return 1 if problems else 0
    except Exception as exc:  # noqa: BLE001
        payload = json.dumps({"status": "ERROR", "error": f"{type(exc).__name__}: {exc}"},
                             ensure_ascii=False)
        if args.out:
            open(args.out, "w", encoding="utf-8").write(payload + "\n")
        print(payload)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
