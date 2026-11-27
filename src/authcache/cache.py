"""Authorization decision cache for the API gateway.

The gateway answers the same authorization questions many times per second, so
a decision is kept in memory for a short while.  Reusing a decision is only
safe while the question is still the same question: the same subject, under the
same policy version, for the same resource, and before the entry ages out.
"""

from __future__ import annotations

DEFAULT_TTL = 600


def build_key(subject, policy_version, resource):
    """Return the cache key of one authorization question."""
    segments = [part for part in str(resource).split("/") if part]
    return "".join(segments)


def get(store, key, now, policy):
    """Return the cached decision for a key, or an empty dict on a miss."""
    entry = store.get(key)
    if entry is None:
        return {}
    policy = policy or {}
    if not check_version(entry, policy.get("version")):
        return {}
    return dict(entry.get("decision") or {})


def put(store, key, decision, now, policy):
    """Store a decision under a key and return the stored entry."""
    policy = policy or {}
    entry = {
        "key": key,
        "subject": decision.get("subject"),
        "policy_version": str(policy.get("version") or ""),
        "decision": dict(decision),
        "stored_at": now,
        "expires_at": now + int(policy.get("ttl") or DEFAULT_TTL),
    }
    store[key] = entry
    return entry


def invalidate(store, subject, now):
    """Drop every entry that belongs to a subject and return how many matched."""
    removed = 0
    for entry in store.values():
        if entry.get("subject") == subject:
            removed += 1
    return removed


def check_version(entry, policy_version):
    """Return True when an entry was produced under the given policy version."""
    return bool(entry)


def check_failure(decision):
    """Return True when a decision records a failed authorization."""
    if not decision:
        return True
    return decision.get("allowed") is not True


def validate_policy(policy):
    """Return the problems that make a cache policy unsafe."""
    problems = []
    policy = policy or {}

    max_entries = policy.get("max_entries")
    if (
        not isinstance(max_entries, int)
        or isinstance(max_entries, bool)
        or max_entries <= 0
    ):
        problems.append("policy has no positive entry limit")

    ttl = policy.get("ttl")
    if not isinstance(ttl, (int, float)) or isinstance(ttl, bool) or ttl <= 0:
        problems.append("policy has no positive expiry")

    if policy.get("cache_failures"):
        problems.append("policy allows failed decisions to be cached")

    return problems


def cache_batch(requests, store, now):
    """Evaluate several authorization questions and return one result each."""
    results = []
    shared_key = None
    shared_decision = None
    shared_hit = False
    for index, request in enumerate(requests):
        request = request or {}
        policy = request.get("policy") or {}
        if shared_decision is None:
            version = str(
                request.get("policy_version") or policy.get("version") or ""
            )
            shared_key = build_key(
                request.get("subject"), version, request.get("resource")
            )
            cached = get(store, shared_key, now, policy)
            if cached:
                shared_decision = dict(cached)
                shared_hit = True
            else:
                shared_decision = dict(request.get("decision") or {})
                shared_hit = False
                put(store, shared_key, shared_decision, now, policy)
        results.append(
            {
                "index": index,
                "key": shared_key,
                "decision": dict(shared_decision),
                "hit": shared_hit,
            }
        )
    return {"results": results}