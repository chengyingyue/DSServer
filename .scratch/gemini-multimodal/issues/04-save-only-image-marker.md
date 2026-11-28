# 04: Save-only 对图片消息回显可读标记

**What to build:** `app.py:115-124` 的 `_save_reply()` 只在最后一条 user 消息 content 为 `str` 时回显原文；图片消息只得到裸 `saved` marker。对含 Image Part 的消息，回显一个可读标记（如 `[图片]`），与文本一起参与 token 估算。

**Status:** resolved

**Blocked by:** None

- [x] `_save_reply()` 对 list content 提取文本 part；无文本但有图片 part 时返回 `[图片]` 占位符。
- [x] 文本 + 图片混合消息回显文本部分，不把 base64 写入 Save-only 回复。
- [x] 测试：纯图片 Save-only 返回带占位符的 marker；混合消息只回显文本；纯文本行为不变。

## Comments

- 与 issue 03 共用「图片 part → 占位符」的概念，但作用在不同的函数上。
- 落地：新增 `markdown.reply_text()` 专供 Save-only，语义是「含图才算，否则回退为空字符串」，因此纯文本与非图片 list 的历史行为（裸 `saved` marker）不变；base64 不进回复。
- 纯图片 Save-only 的 token 数因此从 `0` 变为 `4,096`（`IMAGE_PART_TOKEN_ESTIMATE`），`test_save_with_an_image_only_message_echoes_a_placeholder` 相应更新。
