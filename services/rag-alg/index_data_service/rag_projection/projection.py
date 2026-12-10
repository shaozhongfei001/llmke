"""RAG 投影：从**已提交的解析快照**产出召回单元（V2 / VL1-03 第一步）。

定位
----
线上现有分块发生在解析服务内部（`alg_doc_parse_service/server/controller.py::chunk`），
输入是刚解析出来的 Document 列表；本模块把这件事改成"消费快照"：

    ParseArtifact 快照（parsed_text.md + document_ir.json）
        → 确定性窗口分块（段落边界优先）
        → 每个 chunk 带 parse_artifact_id + MD 码点区间
        → ProjectionResult（只在内存/报告里，不写 ES/Milvus）

刻意**不做**的事
----------------
- 不写索引、不改线上分块路径：本模块只产出结果对象，落库由后续适配器负责。
- 不假装语义分块等价：现有 `Splitter` 是语义/模型驱动，这里先用确定性窗口，
  两者差异必须靠 shadow 对照数据说话，不能口头声明"等价"。
- 不碰原件：只读快照内的 `parsed_text.md`，不重新解析。

并存开关
--------
`ingest.projection.mode = legacy | snapshot | shadow`（默认 legacy）：

- `legacy`   ：继续走现有分块，本模块返回 NOT_APPLICABLE（不偷偷接上）；
- `snapshot` ：只用本模块；
- `shadow`   ：本模块产出结果供对照，线上仍用 legacy；差异写进报告。

未知取值一律拒绝（fail-closed），不允许"写错字就默认走新路径"。
"""

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECTION_VERSION = "rag-projection-v2-window/1.0"
MODES = ("legacy", "snapshot", "shadow")
MODE_ENV = "INGEST_PROJECTION_MODE"


class ProjectionRefused(ValueError):
    """投影被拒绝（配置错、快照不合规、覆盖不完整）。"""

    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class ProjectionPolicy:
    """确定性窗口策略。改任一字段都必须重建，不允许静默变更。"""

    index_name: str
    file_id: str
    chunk_chars: int = 800
    overlap_chars: int = 0
    version: str = PROJECTION_VERSION

    def digest(self):
        core = {"index": self.index_name, "file": str(self.file_id),
                "chunk_chars": self.chunk_chars, "overlap": self.overlap_chars,
                "version": self.version}
        return hashlib.sha256(json.dumps(core, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()


@dataclass
class ProjectionResult:
    status: str
    mode: str
    chunks: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    refusals: list = field(default_factory=list)

    def to_dict(self):
        return {"status": self.status, "mode": self.mode,
                "policy_digest": self.stats.get("policy_digest"),
                "chunks": self.chunks, "stats": self.stats, "refusals": self.refusals}


def mode_from_env(env=None):
    """读并存开关；默认 legacy，未知值直接拒绝。"""
    raw = (env or os.environ).get(MODE_ENV, "legacy")
    mode = str(raw).strip().lower()
    if mode not in MODES:
        raise ProjectionRefused("PROJECTION_MODE_INVALID",
                                f"{MODE_ENV}={raw!r}，允许 {MODES}")
    return mode


def _table_pk(index_name, file_id, ordinal):
    """表格通道主键：table|index|file_id|ordinal（与正文通道分开，避免互相覆盖）。"""
    seed = "|".join(["table", str(index_name).lower(), str(file_id), str(ordinal)])
    return int(hashlib.sha1(seed.encode("utf-8")).hexdigest()[:15], 16)


def _render_table(table):
    """把 IR 表格矩阵渲染成可检索文本（保留表头行与合并格锚点）。"""
    n_rows, n_cols = int(table.get("n_rows") or 0), int(table.get("n_cols") or 0)
    if n_rows <= 0 or n_cols <= 0:
        return ""
    grid = [["" for _ in range(n_cols)] for _ in range(n_rows)]
    for cell in table.get("cells") or []:
        row, col = int(cell["row"]), int(cell["col"])
        rowspan, colspan = int(cell.get("rowspan") or 1), int(cell.get("colspan") or 1)
        if not (0 <= row < n_rows and 0 <= col < n_cols):
            continue
        grid[row][col] = str(cell.get("text") or "")
        # 合并格：把锚点文本铺到覆盖位置，避免渲染出空洞（结构仍由 IR 承载）
        for r in range(row, min(row + rowspan, n_rows)):
            for c in range(col, min(col + colspan, n_cols)):
                if (r, c) != (row, col) and not grid[r][c]:
                    grid[r][c] = grid[row][col]
    return "\n".join(" | ".join(cell for cell in row) for row in grid).strip()


def _chunk_pk(index_name, file_id, seq):
    """平台 chunk 主键：chunk|index|file_id|seq（纯结构种子，不含内容哈希）。

    T-W0-A3（块身份稳定化）：块身份与内容哈希分离。同一 file_id 同一 seq 永远同 pk，
    「改内容」不换 id；内容变化由 content_hash 单独追踪。同文异源（不同 file_id）自然
    得到不同 pk、不合并（对齐 HR-01/02：整数 pk 三者一致，身份不含文本哈希）。
    """
    seed = "|".join(["chunk", str(index_name).lower(), str(file_id), str(seq)])
    return int(hashlib.sha1(seed.encode("utf-8")).hexdigest()[:15], 16)


def _windows(text, chunk_chars, overlap_chars):
    """按段落边界切窗，返回 [(start, end)]，区间是 MD 的 Unicode 码点左闭右开。"""
    if chunk_chars <= 0:
        raise ProjectionRefused("POLICY_INVALID", "chunk_chars must be > 0")
    if overlap_chars < 0 or overlap_chars >= chunk_chars:
        raise ProjectionRefused("POLICY_INVALID", "overlap must satisfy 0 <= overlap < chunk_chars")
    spans, start, n = [], 0, len(text)
    while start < n:
        end = min(start + chunk_chars, n)
        if end < n:
            # 优先在段落边界收口，避免把一个段落从中间劈开
            split = text.rfind("\n\n", start + 1, end)
            if split != -1 and split > start:
                end = split + 2
        spans.append((start, end))
        if end >= n:
            break
        start = max(end - overlap_chars, start + 1)
    return spans


def _check_coverage(text, spans):
    """非空白字符必须被完整覆盖，且尾部不得丢。"""
    covered = bytearray(len(text))
    for start, end in spans:
        for i in range(start, end):
            covered[i] = 1
    lost = [i for i in range(len(text)) if not covered[i] and not text[i].isspace()]
    if lost:
        raise ProjectionRefused("PROJECTION_COVERAGE_LOST",
                                f"{len(lost)} 个非空白字符未覆盖，首个位置={lost[0]}")


def load_artifact(artifact_dir):
    """读快照内的 artifact.json + parsed_text.md + 可选 IR，做基本一致性检查。"""
    root = Path(artifact_dir)
    manifest_path = root / "artifact.json"
    if not manifest_path.is_file():
        raise ProjectionRefused("ARTIFACT_MANIFEST_MISSING", str(manifest_path))
    artifact = json.loads(manifest_path.read_text(encoding="utf-8"))
    text_path = root / "parsed_text.md"
    if not text_path.is_file():
        raise ProjectionRefused("ARTIFACT_PART_MISSING", "parsed_text.md")
    text = text_path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text_path.read_bytes()).hexdigest()
    recorded = next((p["sha256"] for p in artifact.get("parts", [])
                     if p.get("role") == "parsed_text"), None)
    if recorded != digest:
        raise ProjectionRefused("ARTIFACT_TEXT_HASH_MISMATCH",
                                f"清单={recorded} 实际={digest}")
    ir = None
    ir_path = root / "document_ir.json"
    if ir_path.is_file():
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
        if ir.get("content_uid") != artifact.get("content_uid"):
            raise ProjectionRefused("ARTIFACT_IR_UID_MISMATCH",
                                    f"ir={ir.get('content_uid')} artifact={artifact.get('content_uid')}")
    return artifact, text, ir


def project(artifact_dir, policy, mode=None):
    """从快照产出投影结果。不写任何存储。"""
    mode = mode or mode_from_env()
    if mode == "legacy":
        return ProjectionResult(status="NOT_APPLICABLE", mode=mode,
                                stats={"reason": "legacy 模式仍走现有分块，未消费快照"})
    artifact, text, ir = load_artifact(artifact_dir)
    artifact_id = artifact.get("artifact_id")
    if not artifact_id:
        raise ProjectionRefused("ARTIFACT_ID_MISSING", str(artifact_dir))

    blocks = list((ir or {}).get("blocks") or [])
    # units: [(定位方式, start, end, block)]。两种正文块都要产出 chunk：
    #   - text_span  ：块文本能在 parsed_text 里精确定位（DOCX 路径常见）→ 字符区间；
    #   - inline_text：定位失败时的显式退化（MinerU 渲染文本与块文本有空白差异时常见）
    #                  → 用块级定位（block_id + page_no），位置仍可回指，只是不到字符。
    # 只取正文块；表格/图由下方 table 通道承载，避免表格文字重复进正文。
    units = []
    if ir is not None:
        for block in blocks:
            ref = block.get("content_ref") or {}
            kind = ref.get("kind")
            if kind == "text_span":
                start, end = ref.get("start_offset"), ref.get("end_offset")
                if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(text)):
                    raise ProjectionRefused("ARTIFACT_SPAN_OUT_OF_RANGE", f"{block.get('block_id')} {start}..{end}")
                if text[start:end] != ref.get("text"):
                    raise ProjectionRefused("ARTIFACT_SPAN_MISMATCH", str(block.get("block_id")))
                units.append(("text_span", start, end, block))
            elif kind == "inline_text":
                text_value = str(ref.get("text") or "")
                if not text_value.strip():
                    continue
                units.append(("inline_text", None, None, block))
        spans = [(s, e) for (k, s, e, _b) in units if k == "text_span"]
        for (a_start, a_end), (b_start, _b_end) in zip(spans, spans[1:]):
            if b_start < a_end:
                raise ProjectionRefused("ARTIFACT_SPAN_OVERLAP", f"{a_start}..{a_end} / {b_start}")
    else:
        # 无 IR（text-only 快照）：对整篇 MD 做窗口投影，并强制非空白全覆盖。
        spans = _windows(text, policy.chunk_chars, policy.overlap_chars)
        _check_coverage(text, spans)
        units = [("text_span", s, e, None) for (s, e) in spans]

    chunks = []
    for seq, (kind, start, end, block) in enumerate(units):
        if kind == "text_span":
            body = text[start:end]
            locator = {"kind": "text_span", "source": "parsed_text.md",
                       "start_offset": start, "end_offset": end}
        else:
            ref = (block or {}).get("content_ref") or {}
            body = str(ref.get("text") or "")
            locator = {"kind": "block_ref",
                       "block_id": (block or {}).get("block_id"),
                       "page_no": (block or {}).get("page_no")}
        if not body.strip():
            raise ProjectionRefused("PROJECTION_EMPTY_CHUNK", f"seq={seq}")
        chunks.append({
            "seq": seq,
            "channel": "text",
            "pk": _chunk_pk(policy.index_name, policy.file_id, seq),
            "content_hash": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "text": body,
            "locator": locator,
            "parse_artifact_id": artifact_id,
            "content_uid": artifact.get("content_uid"),
            "block_ids": [b.get("block_id") for b in blocks],
        })

    # 表格通道：结构来自 IR 的 table 定义，不把表格当普通正文塞回文本通道。
    table_chunks = []
    for ordinal, table in enumerate((ir or {}).get("tables") or []):
        body = _render_table(table)
        if not body.strip():
            continue                      # 空表不产出空块（IR 里仍保留该表）
        table_chunks.append({
            "seq": len(chunks) + len(table_chunks),
            "channel": "table",
            "pk": _table_pk(policy.index_name, policy.file_id, ordinal),
            "text": body,
            "locator": {"kind": "table_ref", "table_id": table.get("table_id"),
                        "block_id": table.get("block_id")},
            "parse_artifact_id": artifact_id,
            "content_uid": artifact.get("content_uid"),
            "rows": int(table.get("n_rows") or 0),
            "cols": int(table.get("n_cols") or 0),
        })
    chunks.extend(table_chunks)

    quality = artifact.get("quality") or {}
    status = "EMPTY" if not text.strip() else ("SHADOW" if mode == "shadow" else "READY")
    return ProjectionResult(
        status=status, mode=mode, chunks=chunks,
        stats={
            "artifact_id": artifact_id,
            "content_uid": artifact.get("content_uid"),
            "artifact_schema": artifact.get("schema_version"),
            "artifact_quality": quality.get("state"),
            "artifact_capabilities": quality.get("capabilities"),
            "ir_present": ir is not None,
            "ir_blocks": len(blocks),
            "ir_tables": len((ir or {}).get("tables") or []),
            "chars": len(text),
            "chunks": len(chunks),
            "chunks_text": sum(1 for c in chunks if c["channel"] == "text"),
            "chunks_table": len(table_chunks),
            "policy_digest": policy.digest(),
            "chunk_chars": policy.chunk_chars,
            "overlap_chars": policy.overlap_chars,
        })
