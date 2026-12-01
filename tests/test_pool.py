from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dsserver.pool import (
    COOLABLE_STATUSES,
    POOL_PREFIX,
    Cooldown,
    ModelPool,
    _day_key,
    PoolConfigError,
    choose_member,
    is_pool_name,
    model_family_tier,
    parse_pools,
    pool_for,
    rewrite_model,
    rpd_counts,
)
from dsserver.ratelimit import RateLimit, RateLimiter

LIMITS = {
    "gemini-3.6-flash": RateLimit(rpm=4, tpm=230000),
    "gemini-3.8-flash": RateLimit(rpm=4, tpm=230000),
    "gemini-3-flash-preview": RateLimit(rpm=4, tpm=230000),
    "gemini-3.5-flash-lite": RateLimit(rpm=12, tpm=230000),
    "gemini-3.1-flash-lite": RateLimit(rpm=12, tpm=230000),
    "gemini-4-hydrogen": RateLimit(rpm=4, tpm=230000),
}


def test_family_and_tier_classification():
    assert model_family_tier("gemini-3.6-flash") == ("3", "flash")
    assert model_family_tier("gemini-3.8-flash") == ("3", "flash")
    assert model_family_tier("gemini-3-flash-preview") == ("3", "flash")
    assert model_family_tier("gemini-3.5-flash-lite") == ("3", "lite")
    assert model_family_tier("gemini-3.1-flash-lite") == ("3", "lite")
    assert model_family_tier("gemini-4-hydrogen") == ("4", "other")


def test_parse_pools_accepts_single_family_tier():
    raw = {"gemini-3-flash": {"members": ["gemini-3.6-flash", "gemini-3.8-flash"]}}
    pools = parse_pools(raw, LIMITS)
    assert pools["gemini-3-flash"].members == ("gemini-3.6-flash", "gemini-3.8-flash")
    assert pool_for("pool:gemini-3-flash", pools) is pools["gemini-3-flash"]
    assert pool_for("gemini-3-flash", pools) is None
    assert is_pool_name("pool:gemini-3-flash")
    assert not is_pool_name("gemini-3.8-flash")


def test_parse_pools_accepts_lite_pool_across_minor_versions():
    raw = {"gemini-3-flash-lite": {"members": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]}}
    pools = parse_pools(raw, LIMITS)
    pool = pools["gemini-3-flash-lite"]
    assert pool.members == ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
    assert (pool.family, pool.tier) == ("3", "lite")


def test_parse_pools_rejects_mixed_tier():
    raw = {"bad": {"members": ["gemini-3.8-flash", "gemini-3.5-flash-lite"]}}
    with pytest.raises(PoolConfigError, match="mixes"):
        parse_pools(raw, LIMITS)


def test_parse_pools_rejects_mixed_family():
    raw = {"bad": {"members": ["gemini-3.6-flash", "gemini-4-hydrogen"]}}
    with pytest.raises(PoolConfigError, match="mixes"):
        parse_pools(raw, LIMITS)


@pytest.mark.parametrize(
    "raw",
    [
        {"empty": {"members": []}},
        {"nomembers": {"foo": "bar"}},
        {"unknown": {"members": ["not-a-model"]}},
        {"dup": {"members": ["gemini-3.6-flash", "gemini-3.6-flash"]}},
        {"nested": {"members": ["pool:gemini-3-flash"]}},
        {"pool:bad": {"members": ["gemini-3.6-flash"]}},
    ],
)
def test_parse_pools_rejects_invalid(raw):
    with pytest.raises(PoolConfigError):
        parse_pools(raw, LIMITS)


def test_rpd_counts_reads_resolved_model_and_survives_restart(tmp_path):
    today = datetime.now(timezone.utc).date().isoformat()
    yesterday = "2020-01-01T00:00:00+00:00"
    records = [
        {"kind": "chat", "ts": f"{today}T10:00:00+00:00", "request": {"model": "pool:gemini-3-flash"}, "meta": {"resolved_model": "gemini-3.8-flash"}},
        {"kind": "chat", "ts": f"{today}T11:00:00+00:00", "request": {"model": "gemini-3.6-flash"}},
        {"kind": "chat", "ts": yesterday, "request": {"model": "gemini-3.8-flash"}},
        {"kind": "failure", "ts": f"{today}T12:00:00+00:00", "request": {"model": "gemini-3.8-flash"}},
    ]
    counts = rpd_counts(
        records,
        ("gemini-3.6-flash", "gemini-3.8-flash", "gemini-3-flash-preview"),
        day=today,
    )
    assert counts["gemini-3.6-flash"] == 1
    assert counts["gemini-3.8-flash"] == 1
    assert counts["gemini-3-flash-preview"] == 0


def test_day_key_uses_beijing_1600_boundary():
    # 07:59 UTC = 15:59 Beijing: still the previous Google RPD day.
    assert _day_key("2026-11-30T07:59:59+00:00") == "2026-11-29"
    # 08:00 UTC = 16:00 Beijing: Google's RPD day flips here.
    assert _day_key("2026-11-30T08:00:00+00:00") == "2026-11-30"
    assert _day_key("2026-11-30T10:05:00+08:00") == "2026-11-29"
    assert _day_key("2026-11-30T16:00:00+08:00") == "2026-11-30"


def test_rpd_counts_default_day_follows_beijing_boundary(monkeypatch):
    class FrozenDatetime:
        @staticmethod
        def now(tz):
            return datetime(2026, 11, 30, 7, 59, 59, tzinfo=timezone.utc)

        @staticmethod
        def fromisoformat(value):
            return datetime.fromisoformat(value)

    monkeypatch.setattr("dsserver.pool.datetime", FrozenDatetime)
    records = [
        {"kind": "chat", "ts": "2026-11-29T20:00:00+00:00", "request": {"model": "gemini-3.6-flash"}},
        {"kind": "chat", "ts": "2026-11-30T08:00:00+00:00", "request": {"model": "gemini-3.6-flash"}},
    ]

    assert rpd_counts(records, ("gemini-3.6-flash",))["gemini-3.6-flash"] == 1


def test_choose_member_prefers_lowest_rpd():
    pool = ModelPool("p", ("gemini-3.6-flash", "gemini-3.8-flash"), "3", "flash")
    limiter = RateLimiter(LIMITS, clock=lambda: 0.0)
    counts = {"gemini-3.6-flash": 5, "gemini-3.8-flash": 1}

    assert choose_member(pool, limiter, counts) == "gemini-3.8-flash"


def test_choose_member_breaks_rpd_tie_by_headroom():
    pool = ModelPool("p", ("gemini-3.6-flash", "gemini-3.8-flash"), "3", "flash")
    limiter = RateLimiter(LIMITS, clock=lambda: 0.0)
    limiter.admit("gemini-3.6-flash", 100000)
    counts = {"gemini-3.6-flash": 2, "gemini-3.8-flash": 2}

    assert choose_member(pool, limiter, counts) == "gemini-3.8-flash"


def test_choose_member_excludes_tried_members():
    pool = ModelPool("p", ("gemini-3.6-flash", "gemini-3.8-flash"), "3", "flash")
    limiter = RateLimiter(LIMITS, clock=lambda: 0.0)
    counts = {"gemini-3.6-flash": 0, "gemini-3.8-flash": 5}

    assert choose_member(pool, limiter, counts, exclude=frozenset({"gemini-3.8-flash"})) == "gemini-3.6-flash"
    assert choose_member(pool, limiter, counts, exclude=frozenset({"gemini-3.6-flash", "gemini-3.8-flash"})) is None


def test_cooling_member_is_ranked_last_despite_lowest_rpd():
    # A member that keeps failing never gains an RPD count, so it looks freest
    # and would be picked forever. Cooling must outrank the RPD signal.
    pool = ModelPool("p", ("gemini-3.6-flash", "gemini-3.8-flash"), "3", "flash")
    limiter = RateLimiter(LIMITS, clock=lambda: 0.0)
    cooling = Cooldown(60, clock=lambda: 0.0)
    counts = {"gemini-3.6-flash": 5, "gemini-3.8-flash": 0}

    assert choose_member(pool, limiter, counts, cooling=cooling) == "gemini-3.8-flash"
    cooling.mark("gemini-3.8-flash")
    assert choose_member(pool, limiter, counts, cooling=cooling) == "gemini-3.6-flash"


def test_cooling_expires_after_its_window():
    now = [0.0]
    cooling = Cooldown(60, clock=lambda: now[0])
    cooling.mark("gemini-3.8-flash")

    now[0] = 59.9
    assert cooling.active("gemini-3.8-flash")
    now[0] = 60.0
    assert not cooling.active("gemini-3.8-flash")


def test_all_members_cooling_still_yields_a_member():
    # Cooling is a preference, not a wall: the Bridge must not turn an upstream
    # wobble into its own refusal.
    pool = ModelPool("p", ("gemini-3.6-flash", "gemini-3.8-flash"), "3", "flash")
    limiter = RateLimiter(LIMITS, clock=lambda: 0.0)
    cooling = Cooldown(60, clock=lambda: 0.0)
    counts = {"gemini-3.6-flash": 5, "gemini-3.8-flash": 0}
    cooling.mark("gemini-3.6-flash")
    cooling.mark("gemini-3.8-flash")

    assert choose_member(pool, limiter, counts, cooling=cooling) == "gemini-3.8-flash"


def test_cooldown_zero_seconds_is_a_noop():
    cooling = Cooldown(0)
    cooling.mark("gemini-3.6-flash")

    assert not cooling.active("gemini-3.6-flash")


def test_client_errors_are_not_coolable():
    # A bad request or a bad key is not a model fault; cooling a sibling for it
    # would spread one broken request across the whole Pool.
    assert {429, 500, 502, 503, 504} <= COOLABLE_STATUSES
    assert not COOLABLE_STATUSES & {400, 401, 403, 404}


def test_rewrite_model_changes_only_top_level_model():
    body = b'{"model":"pool:gemini-3-flash","messages":[{"role":"user","content":"hi"}],"stream":false}'
    out = rewrite_model(body, "gemini-3.8-flash")
    import json

    data = json.loads(out)
    assert data["model"] == "gemini-3.8-flash"
    assert data["messages"] == [{"role": "user", "content": "hi"}]
    assert data["stream"] is False
