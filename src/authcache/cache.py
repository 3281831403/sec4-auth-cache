"""Authorization decision cache for the API gateway.

The gateway answers the same authorization questions many times per second, so
a decision is kept in memory for a short while.  Reusing a decision is only
safe while the question is still the same question: the same subject, under the
same policy version, for the same resource, and before the entry ages out.
"""

from __future__ import annotations

from urllib.parse import quote

DEFAULT_TTL = 600


def _part(value):
    """Encode one key part so separators inside a value cannot collide."""
    return quote("" if value is None else str(value), safe="")


def build_key(subject, policy_version, resource):
    """Return the cache key of one authorization question.

    Each part is percent-encoded, so the separator can never appear inside a
    part.  Subject, policy version and resource all take part in the key; two
    different questions therefore never share a key.
    """
    return "|".join(
        (_part(subject), _part(policy_version), _part(resource))
    )


def _expired(entry, now):
    expires_at = entry.get("expires_at")
    if not isinstance(expires_at, (int, float)) or isinstance(expires_at, bool):
        return True
    return now >= expires_at


def get(store, key, now, policy):
    """Return the cached decision for a key, or an empty dict on a miss.

    A miss happens when the key is absent, the entry has expired (in which
    case it is dropped), or the entry was produced under another policy
    version.
    """
    entry = store.get(key)
    if entry is None:
        return {}
    if _expired(entry, now):
        store.pop(key, None)
        return {}
    if not check_version(entry, (policy or {}).get("version")):
        return {}
    return dict(entry.get("decision") or {})


def _valid_limit(policy):
    max_entries = policy.get("max_entries")
    if not isinstance(max_entries, int) or isinstance(max_entries, bool):
        return None
    if max_entries <= 0:
        return None
    return max_entries


def _valid_ttl(policy):
    ttl = policy.get("ttl")
    if not isinstance(ttl, (int, float)) or isinstance(ttl, bool):
        return None
    if ttl <= 0:
        return None
    return ttl


def put(store, key, decision, now, policy):
    """Store a decision under a key and return the stored entry.

    Failed decisions are never cached, and a policy without a usable entry
    limit or expiry cannot be enforced, so nothing is stored for it.  After a
    write the store is trimmed to the oldest-written entries while it exceeds
    the limit.
    """
    policy = policy or {}
    decision = decision or {}
    if check_failure(decision):
        return {}

    max_entries = _valid_limit(policy)
    ttl = _valid_ttl(policy)
    if max_entries is None or ttl is None:
        return {}

    entry = {
        "key": key,
        "subject": decision.get("subject"),
        "policy_version": str(policy.get("version") or ""),
        "decision": dict(decision),
        "stored_at": now,
        "expires_at": now + ttl,
    }
    store[key] = entry

    while len(store) > max_entries:
        oldest_key = None
        oldest_at = None
        for candidate, candidate_entry in store.items():
            candidate_at = candidate_entry.get("stored_at")
            if oldest_at is None or candidate_at < oldest_at:
                oldest_at = candidate_at
                oldest_key = candidate
        if oldest_key is None:
            break
        store.pop(oldest_key, None)

    return entry


def invalidate(store, subject, now):
    """Drop every entry that belongs to a subject and return how many matched."""
    doomed = [
        key for key, entry in store.items() if entry.get("subject") == subject
    ]
    for key in doomed:
        store.pop(key, None)
    return len(doomed)


def check_version(entry, policy_version):
    """Return True when an entry was produced under the given policy version."""
    if not entry:
        return False
    expected = "" if policy_version is None else str(policy_version)
    return str(entry.get("policy_version") or "") == expected


def check_failure(decision):
    """Return True when a decision records a failed authorization."""
    if not decision:
        return True
    return decision.get("allowed") is not True


def validate_policy(policy):
    """Return the problems that make a cache policy unsafe."""
    problems = []
    policy = policy or {}

    if _valid_limit(policy) is None:
        problems.append("policy has no positive entry limit")

    if _valid_ttl(policy) is None:
        problems.append("policy has no positive expiry")

    if policy.get("cache_failures"):
        problems.append("policy allows failed decisions to be cached")

    return problems


def cache_batch(requests, store, now):
    """Evaluate several authorization questions and return one result each.

    Every request is answered from its own subject, policy version and
    resource; no request may reuse another request's key or decision.
    """
    results = []
    for index, request in enumerate(requests):
        request = request or {}
        policy = dict(request.get("policy") or {})
        version = str(
            request.get("policy_version") or policy.get("version") or ""
        )
        policy["version"] = version

        key = build_key(
            request.get("subject"), version, request.get("resource")
        )
        cached = get(store, key, now, policy)
        if cached:
            decision = dict(cached)
            hit = True
        else:
            decision = dict(request.get("decision") or {})
            hit = False
            put(store, key, decision, now, policy)

        results.append(
            {
                "index": index,
                "key": key,
                "decision": decision,
                "hit": hit,
            }
        )
    return {"results": results}
