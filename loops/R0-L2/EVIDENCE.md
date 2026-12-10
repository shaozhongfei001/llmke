# R0-L2 证据登记（T-W0-A3 块身份稳定化）

## 交付物

| 类型 | 路径 |
|---|---|
| 交付说明 | `docs/architecture/W0-A3-块身份稳定化.md` |
| 代码(四处) | `rag_projection/projection.py`、`alg_doc_parse_service/server/utils.py`、`index_fulltext_service/.../es.py`、`index_vector_service/.../milvus_kb_service.py` |
| 测试 | `tests/test_rag_projection.py`（新增 3 反例 + 改 1 断言） |

## 核心改动

- pk 种子：`chunk|index|file_id|seq|sha1(text)` → `chunk|index|file_id|seq`（纯结构，去内容哈希）。
- chunk 新增 `content_hash=sha256(text)`，与 pk 分离。
- 四处 pk 生成同步改动，保持 ES _id = Milvus pk = 图 source.pk（HR-01）。

## 测试结果

- `test_rag_projection.py`：16 passed
- `test_graph_engine_mapping.py`：8 passed
- `test_projection_read.py`：4 passed
- 回归（projection+mapping+rebuild+delta+pipeline）：55 passed

## 边界

- 未执行实际迁移（影子双写由 T-W2-D4 承接）。
- 本 loop 为 diagnostic（工程候选），无独立 QA 签署；权威状态在 `docs/v2-tasks/TASKS.yaml`。
