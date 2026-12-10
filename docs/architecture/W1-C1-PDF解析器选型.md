# W1-C1 PDF 解析器选型（替代 MinerU）

> 任务：`T-W1-C1`（Review A-3），loop `R1-L4`，owner=python-engineer。
> 日期：2026-11-16。
> 纪律：选型绑定本机实测证据；不把「能 import」当「能解析」。

---

## 0. 结论

数字 PDF（有文本层）用 **PyMuPDF（fitz）** 替代 MinerU：实测 fitz 能从真实 PDF 抽出文本 + 布局块（bbox），足以构建 `document_ir.json` 的 `text_span` 坐标，且纯本地、零模型依赖、确定性。扫描 PDF（无文本层）仍需 OCR（MinerU），其权重目录 `/home/szf/mineru` 存在、但 `magic-pdf` CLI 与 `MINERU_TOOLS_CONFIG_JSON` 缺失——需补齐 CLI/配置后才可用，**不得**在缺失时降级为 text-only。

选型分层（与 doc2md `pdf_sniffing` 的 digital/scanned 分流天然衔接）：

| PDF 类型 | 嗅探判据 | 解析器 | 产出 | 状态 |
|---|---|---|---|---|
| 数字 PDF | 有文本层 | **PyMuPDF(fitz)** | 文本 + 布局块 → `document_ir.json` | **本机可用（实测）** |
| 扫描 PDF | 无文本层 | MinerU（OCR） | OCR 布局 → `document_ir.json` | 权重有、CLI/配置缺（需补齐） |

---

## 1. 本机解析器可用性实测（事实）

命令：`/home/szf/anaconda3/bin/python` 解析 `coordination/samples/pdf-digital.pdf`（真实数字 PDF，含金额 `2,983,333.33 CNY`）。

| 解析器 | 结果 | 证据 |
|---|---|---|
| `pypdf` | 文本可抽：1 页 / 677 chars，含金额 | `extract_text()` |
| `fitz`（PyMuPDF） | 文本 + 布局块：1 页 / 678 chars / 3 text blocks，块含 bbox | `get_text("blocks")` → `(x0,y0,x1,y1,text)` |
| `magic_pdf`（MinerU） | **不可用**：`magic-pdf` CLI=`None`、`MINERU_TOOLS_CONFIG_JSON`=`None`；仅权重目录 `/home/szf/mineru` 存在 | `shutil.which` / `os.environ` |

关键判据：fitz 的 `get_text("blocks")` 返回带 **bbox 坐标 + 文本** 的布局块（`(72.0, 54.8, 208.9, 76.8, 'Digital PDF sample')`），这足以支撑 `document_ir.json` 的 `text_span`（`start_offset/end_offset` 指向 `parsed_text.md` 码点区间）。

---

## 2. 与既有链路的衔接

- **doc2md 已有 `pdf_sniffing`（014 QA_PASS）**：`sniff_pdf` 区分 `PDF_DIGITAL` / `PDF_SCANNED_OR_IMAGE`，路由由 `parser_router.py` 决定。本选型**不改嗅探**，只在 `PDF_DIGITAL` 分支把解析器从 MinerU 换成 fitz。
- **doc2md 已有 `native_office_ir.py`（DOCX/XLSX 原生 IR）**：fitz 版 PDF IR 与之同构——正文文本组成 `parsed_text.md`（坐标基准），布局块映射为 `text_span` block，不伪造精确引用。
- **llmke 侧 `scripts/v2_fill_mineru_ir.py` 的补口**：fitz 版产出原生 IR 后，该补口脚本即可退役（不再需要平台侧补 IR）。

---

## 3. 验收口径（对齐 T-W1-C1）

- **正例**：数字 PDF 真实文件走完整链路 → `parsed_text.md` + `document_ir.json`（含 `text_span` 坐标 + `tables` 若有）+ `parsed_metadata.json` + `parse_manifest.json` 四件套，`document_ir.json` 通过 schema 校验。
- **反例**：
  1. `txt` 文件**不得**回落 LibreOffice 老路径（不是 PDF，路由拒）；
  2. 数字 PDF 若 fitz 抽不到文本（空）→ **不得降级 text-only**，应报「解析失败」而非伪造 ParseArtifact；
  3. 扫描 PDF 在 MinerU CLI/配置缺失时 → **显式报「OCR 不可用」**，不静默降级。

---

## 4. 待办与边界

- **本任务边界**：产出选型决策 + 本机可用性实测；**fitz 版 PDF IR 解析器的实现**属 doc2md 侧（`doc2md-evolution` 团队的 015 批次，`parser_name="image_ocr"` 与 `pdf_sniffing` 已就绪），不在 llmke 侧重复造。
- **MinerU 补齐**（扫描 PDF OCR）：`magic-pdf` CLI + `MINERU_TOOLS_CONFIG_JSON` 指向 `/home/szf/mineru` 的权重，属环境配置，需部署侧补齐。
- **数字 PDF 的表格**：fitz 能抽文本但**不直接给表格矩阵**；含表格的 PDF 若需结构化 `tables[]`，需 fitz 的表格检测（`page.find_tables()`）或保持「表格文字进正文、结构留待 OCR/后续」——这是 fitz 方案的主要短板，须在实现时明确不夸大。

---

## 5. 事实 / 推断边界

- **事实**：§1 的解析器可用性来自本会话真实命令输出（pypdf/fitz 抽取成功、magic_pdf CLI/配置缺失）。
- **推断**：「fitz 布局块能映射为 document_ir 的 text_span」是基于 `native_office_ir.py` 同构机制的推断，**未实现验证**（属 doc2md 侧实现任务）。
- **判断**：数字 PDF 用 fitz、扫描 PDF 用 MinerU 的分层，是架构判断，可被 Owner/独立评审推翻。

## 6. 交付物

- 本选型：`docs/architecture/W1-C1-PDF解析器选型.md`
