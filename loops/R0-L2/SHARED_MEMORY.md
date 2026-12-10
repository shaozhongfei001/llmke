# R0-L2 共享记忆（T-W0-A3）

## 事实锚点

- 四处 pk 种子已统一为 `chunk|index|file_id|seq`（去 sha1(text)）。
- chunk 新增 `content_hash=sha256(text)`。
- 测试：projection 16 / mapping 8 / projection_read 4，回归 55 passed。

## 判断

- 迁移走影子双写 + 原子切换（衔接 T-W2-D4），禁止原地覆盖。

## 下游

- T-W0-A1 依赖本结论：块身份稳定后，增量漂移根因可聚焦社区重算/来源映射。
