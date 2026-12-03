import time

import fakeredis

from cache import Cache, MemoryBackend, RedisBackend


def memory():
    return Cache(MemoryBackend(max_items=3), "memory")


def redis_cache():
    return Cache(RedisBackend(fakeredis.FakeRedis()), "redis")


def test_memory_set_get_delete():
    c = memory()
    c.set("a", b"1")
    assert c.get("a") == b"1"
    c.delete("a")
    assert c.get("a") is None


def test_json_roundtrip():
    c = memory()
    c.set_json("k", {"x": [1, 2], "y": "z"})
    assert c.get_json("k") == {"x": [1, 2], "y": "z"}
    assert c.get_json("yoq") is None


def test_ttl_expires():
    c = memory()
    c.set("a", b"1", ttl=0)
    time.sleep(0.01)
    assert c.get("a") is None


def test_lru_eviction():
    c = memory()
    for k in "abc":
        c.set(k, b"x")
    c.get("a")          # 'a' yangilandi, eng eskisi endi 'b'
    c.set("d", b"x")    # sig'im 3 ta
    assert c.get("b") is None and c.get("a") == b"x" and c.get("d") == b"x"


def test_redis_backend_roundtrip_and_ttl():
    c = redis_cache()
    c.set_json("k", {"a": 1}, ttl=60)
    assert c.get_json("k") == {"a": 1}
    assert 0 < c.backend.client.ttl("easytalk:k") <= 60
    c.delete("k")
    assert c.get("k") is None


def test_redis_clear_only_own_prefix():
    c = redis_cache()
    c.backend.client.set("boshqa:kalit", b"1")
    c.set("a", b"1")
    c.clear()
    assert c.get("a") is None
    assert c.backend.client.get("boshqa:kalit") == b"1"


def test_redis_failure_is_treated_as_miss():
    class Broken:
        def get(self, *a, **k): raise ConnectionError("o'chiq")
        def set(self, *a, **k): raise ConnectionError("o'chiq")
        def delete(self, *a, **k): raise ConnectionError("o'chiq")

    c = Cache(RedisBackend(Broken()), "redis")
    c.set("a", b"1")           # xato ko'tarilmaydi
    assert c.get("a") is None
    c.delete("a")
