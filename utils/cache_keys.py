"""Stable cache-key helpers shared across application services."""
import hashlib


def make_cache_key(*parts):
    """Build a deterministic, prefix-scannable cache key.

    The first component remains visible as a namespace so invalidation can
    target keys with Redis SCAN patterns without storing a separate index.
    """
    raw = "|".join(str(part) for part in parts)
    prefix = str(parts[0]) if parts else "k"
    digest = hashlib.md5(raw.encode()).hexdigest()
    return f"res_web:{prefix}:{digest}"
