# 01: Token Estimate 计入 tools 与图片 part

**What to build:** `count_messages()` 目前只取 `text` part（`tokens.py:162-181`），漏掉 tools 定义和 Image Part。扩展 Token Estimate：messages 文本照旧，tools 定义序列化后计入，Image Part 按有界的近似 token  allowance 计入（不按 base64 字面量分词）。Usage 仍是权威。

**Status:** resolved

**Blocked by:** None

- [x] `count_messages` 或新增入口在请求级别同时接收 messages 与 tools；调用方 `app.py:881` 相应更新。
- [x] Image Part 估算有明确、有界的规则（例如每张图固定上限），并有测试断言不会随 base64 长度线性膨胀。
- [x] 保留既有 `tokens.py` 的文本提取语义用于上传文件估算（`estimate_upload`/`extract_json_text`），不改变它们。
- [x] 测试：带 tools 的请求估算高于纯文本；带图片的请求估算高于无图版本；图片 base64 加倍时估算不变。

## Comments

- 实测依据：exchanges.jsonl 第 180 行 Google prompt_tokens 148,865；本地估算 114,586；纯文本分词 114,572、tools 定义 24,127、base64 字面量分词 92,082（不可采用）。
- 落地：新增 `count_request(messages, counter, tools)`，文本走 `count_messages`，tools 单独计，每个 Image Part 固定 `IMAGE_PART_TOKEN_ESTIMATE = 4096`。准入（`app.py:884`）与 Save-only 都改用它。
- 复算同一历史请求：114,572 → 142,743，与 Google 148,865 的缺口从 34,293 降到 6,122（约 4%），且 4,096/图 小于 Google 单图上限，仍留安全余量。
