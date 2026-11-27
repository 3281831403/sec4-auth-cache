"""Public acceptance tests for the authorization decision cache."""

from authcache import build_key, cache_batch, get, invalidate, put

POLICY = {
    "version": "v1",
    "max_entries": 4,
    "ttl": 600,
    "cache_failures": False,
}


def _entry(subject, allowed=True, reason="role"):
    return {"subject": subject, "allowed": allowed, "reason": reason}


def test_build_key_separates_subject_and_policy_version():
    baseline = build_key("alice", "v1", "/reports/7")

    assert baseline == build_key("alice", "v1", "/reports/7")
    assert baseline != build_key("bob", "v1", "/reports/7")
    assert baseline != build_key("alice", "v2", "/reports/7")


def test_get_returns_fresh_decision_and_drops_expired_entry():
    store = {}
    policy = dict(POLICY, ttl=10)
    key = build_key("alice", "v1", "/reports/7")
    decision = _entry("alice")

    put(store, key, decision, 0, policy)

    assert get(store, key, 5, policy) == decision
    assert get(store, key, 10, policy) == {}


def test_put_keeps_the_store_under_the_entry_limit():
    store = {}
    policy = dict(POLICY, max_entries=2)

    for index in range(3):
        key = build_key("alice", "v1", "/reports/" + str(index))
        put(store, key, _entry("alice"), index, policy)

    assert len(store) <= 2


def test_invalidate_removes_every_entry_for_the_subject():
    store = {}
    alice_a = build_key("alice", "v1", "/reports/a")
    alice_b = build_key("alice", "v1", "/reports/b")
    bob = build_key("bob", "v1", "/reports/c")

    put(store, alice_a, _entry("alice"), 0, POLICY)
    put(store, alice_b, _entry("alice"), 0, POLICY)
    put(store, bob, _entry("bob"), 0, POLICY)

    assert invalidate(store, "alice", 1) == 2
    assert get(store, alice_a, 1, POLICY) == {}
    assert get(store, alice_b, 1, POLICY) == {}
    assert get(store, bob, 1, POLICY) == _entry("bob")


def test_cache_batch_keeps_two_requests_independent():
    store = {}
    requests = [
        {
            "subject": "alice",
            "policy_version": "v1",
            "resource": "/reports/a",
            "decision": _entry("alice"),
            "policy": POLICY,
        },
        {
            "subject": "bob",
            "policy_version": "v1",
            "resource": "/reports/b",
            "decision": _entry("bob", reason="auditor"),
            "policy": POLICY,
        },
    ]

    results = cache_batch(requests, store, 0)["results"]

    assert [item["index"] for item in results] == [0, 1]
    assert results[0]["key"] == build_key("alice", "v1", "/reports/a")
    assert results[1]["key"] == build_key("bob", "v1", "/reports/b")
    assert results[0]["decision"]["subject"] == "alice"
    assert results[1]["decision"]["subject"] == "bob"
    assert results[0]["hit"] is False
    assert results[1]["hit"] is False