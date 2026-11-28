# 02: retry-after 反映真实可准入时间

**What to build:** `ratelimit.py:81-84` 的 `_retry_after()` 只算最早一条事件滑出 60 秒窗口的时刻，没检查那一刻剩余 token 是否已降到天花板以下。结果是客户端等到 47 秒重试仍被拦（再等 57 秒）。改为模拟逐条滑出，直到 `剩余 token + 本次估算 ≤ tpm` 且 `剩余条数 + 1 ≤ rpm`，返回该等待秒数；没有可行时刻时给出一个保守上限（窗口长度）。

**Status:** resolved

**Blocked by:** None

- [x] `_retry_after` 接收本次请求的 `input_tokens`，按 rpm 与 tpm 两个维度算真实等待。
- [x] 返回至少 1 秒、至多 60 秒；无可行时刻时返回 60。
- [x] 测试：早期事件滑出后仍超 TPM 时，retry-after 大于最早事件到期时间；RPM 与 TPM 分别触发时都正确。
- [x] `record_failure` 记录的 `retry_after` 随之变化，无需改格式。

## Comments

- 实测依据：第 181 行 retry_after=47，第 183 行 retry_after=57，两次均为 tpm 维度。
- 落地：`_retry_after(events, now, input_tokens, limit)` 逐条滑出并同时校验 `剩余条数 + 1 ≤ rpm` 与 `剩余 token + 本次估算 ≤ tpm`；`input_tokens` 为 None（tokenizer 失败）时退化为原「最早事件到期」口径。
- 测试 `test_retry_after_skips_past_events_that_still_leave_too_much_usage` 锁住了「仅最老事件过期仍不够」这一分支：期望 45s 而非 40s。
