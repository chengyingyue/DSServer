from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from .ratelimit import RateLimiter

POOL_PREFIX = "pool:"
_FAMILY = re.compile(r"gemini-(\d+)")
_LITE = "flash-lite"
_FLASH = "flash"

# Google resets RPD at midnight Pacific Time. Expressed in Beijing time that
# is 16:00 (UTC+8 vs PST UTC-8), so the local RPD day runs 16:00 -> 15:59:59
# Beijing time. Keep the boundary in Beijing time: no Pacific-timezone
# database lookup, and no need for the owner to think in Pacific time.
BEIJING_TZ = timezone(timedelta(hours=8))
RPD_RESET_HOUR_BEIJING = 16


class PoolConfigError(ValueError):
    """Raised when a [pools] table is invalid."""


@dataclass(frozen=True)
class ModelPool:
    name: str
    members: tuple[str, ...]
    family: str
    tier: str

    @property
    def virtual_name(self) -> str:
        return f"{POOL_PREFIX}{self.name}"


def model_family_tier(model: str) -> tuple[str, str]:
    """Derive the signature-compatibility family and tier from a model name.

    A thought signature is only understood by the family and tier that produced
    it, so a Pool may only contain models that agree on both (ADR 0010).
    """
    match = _FAMILY.search(model)
    family = match.group(1) if match else "unknown"
    lowered = model.lower()
    if _LITE in lowered:
        tier = "lite"
    elif _FLASH in lowered:
        tier = "flash"
    else:
        tier = "other"
    return family, tier


def parse_pools(value: object, rate_limits: Mapping[str, Any]) -> dict[str, ModelPool]:
    """Parse and validate the [pools] config table.

    Pool membership is constrained to one family and tier so drifting inside a
    Pool never crosses a thought-signature compatibility boundary.
    """
    if not isinstance(value, dict):
        return {}
    pools: dict[str, ModelPool] = {}
    for name, raw in value.items():
        pool_name = str(name)
        if not pool_name or pool_name.startswith(POOL_PREFIX):
            raise PoolConfigError(f"invalid pool name: {pool_name!r}")
        if not isinstance(raw, dict):
            raise PoolConfigError(f"pool {pool_name!r} must be a table")
        members = raw.get("members")
        if not isinstance(members, list) or not members:
            raise PoolConfigError(f"pool {pool_name!r} needs a non-empty members list")
        names = tuple(str(member) for member in members)
        if len(set(names)) != len(names):
            raise PoolConfigError(f"pool {pool_name!r} has duplicate members")
        for member in names:
            if member.startswith(POOL_PREFIX):
                raise PoolConfigError(f"pool {pool_name!r} member cannot be a pool: {member!r}")
            if member not in rate_limits:
                raise PoolConfigError(
                    f"pool {pool_name!r} member {member!r} has no rate_limits entry"
                )
        families = {model_family_tier(member)[0] for member in names}
        tiers = {model_family_tier(member)[1] for member in names}
        if len(families) > 1 or len(tiers) > 1:
            raise PoolConfigError(
                f"pool {pool_name!r} mixes families {sorted(families)} or tiers {sorted(tiers)}"
            )
        pools[pool_name] = ModelPool(
            name=pool_name,
            members=names,
            family=families.pop(),
            tier=tiers.pop(),
        )
    return pools


def is_pool_name(model: str | None) -> bool:
    return isinstance(model, str) and model.startswith(POOL_PREFIX)


def pool_for(model: str | None, pools: Mapping[str, ModelPool]) -> ModelPool | None:
    if not is_pool_name(model):
        return None
    assert model is not None
    return pools.get(model[len(POOL_PREFIX):])


def _day_key(ts: str) -> str:
    """Google's RPD day for a Record, labelled by its Beijing start date.

    Google resets at midnight Pacific Time = 16:00 Beijing time (PST). A day
    therefore runs 16:00 CST to 15:59:59 CST and is named by the date it
    starts. Naive timestamps are read as UTC, as Record timestamps are. Safe
    on malformed timestamps.
    """
    try:
        parsed = datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        return ts[:10]
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    beijing = parsed.astimezone(BEIJING_TZ)
    if beijing.hour < RPD_RESET_HOUR_BEIJING:
        beijing -= timedelta(days=1)
    return beijing.date().isoformat()


def rpd_counts(
    records: list[dict[str, Any]],
    members: tuple[str, ...],
    day: str | None = None,
) -> Counter[str]:
    """Count today's forwarded requests per real model from the Facts Store.

    RPD is a Google-side counter the Bridge cannot read directly. Records are
    the Bridge's authoritative local mirror and survive a restart, so they are
    the basis for the primary routing signal (ADR 0010).
    """
    target = day or _day_key(datetime.now(timezone.utc).isoformat())
    counts: Counter[str] = Counter({member: 0 for member in members})
    accepted = set(members)
    for record in records:
        if record.get("kind") != "chat":
            continue
        if _day_key(str(record.get("ts", ""))) != target:
            continue
        meta = record.get("meta") or {}
        model = meta.get("resolved_model") or (record.get("request") or {}).get("model")
        if model in accepted:
            counts[str(model)] += 1
    return counts


def choose_member(
    pool: ModelPool,
    limiter: RateLimiter,
    counts: Counter[str],
    *,
    exclude: frozenset[str] = frozenset(),
) -> str | None:
    """Pick the member with the lowest same-day RPD, then most TPM/RPM headroom.

    `exclude` holds members already tried for this request (local-wall retry,
    issue 03). Returns None when no eligible member remains.
    """
    eligible = [m for m in pool.members if m not in exclude]
    if not eligible:
        return None

    # Lowest RPD first; among ties prefer most TPM headroom, then RPM, then the
    # pool's configured order (stable via the enumerate index).
    ranked = sorted(
        enumerate(eligible),
        key=lambda pair: (
            counts[pair[1]],
            -limiter.headroom(pair[1])[0],
            -limiter.headroom(pair[1])[1],
            pair[0],
        ),
    )
    return ranked[0][1]


def rewrite_model(body: bytes, model: str) -> bytes:
    """Replace the top-level `model` field of a chat request body."""
    import json

    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("chat body must be a JSON object")
    data["model"] = model
    return json.dumps(data, ensure_ascii=False).encode("utf-8")
