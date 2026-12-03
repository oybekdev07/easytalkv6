"""Kesh: REDIS_URL berilsa Redis, bo'lmasa xotiradagi (LRU + TTL) kesh.

Kesh hech qachon ilovani yiqitmaydi: Redis ishlamasa, so'rov oddiygina
"kesh yo'q" deb hisoblanadi va baza/asl manbadan olinadi.
"""
import json
import os
import threading
import time
from collections import OrderedDict
from typing import Any, Optional

from logger import get_logger

log = get_logger("cache")


class MemoryBackend:
    def __init__(self, max_items: int = 500):
        self.max_items = max_items
        self._data: "OrderedDict[str, tuple[bytes, float]]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[bytes]:
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            value, expires = item
            if expires < time.monotonic():
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: str, value: bytes, ttl: int) -> None:
        with self._lock:
            self._data[key] = (value, time.monotonic() + ttl)
            self._data.move_to_end(key)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)

    def delete(self, *keys: str) -> None:
        with self._lock:
            for k in keys:
                self._data.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


class RedisBackend:
    def __init__(self, client):
        self.client = client

    def get(self, key: str) -> Optional[bytes]:
        try:
            return self.client.get(key)
        except Exception as e:
            log.warning("Redis get xatosi: %s", e)
            return None

    def set(self, key: str, value: bytes, ttl: int) -> None:
        try:
            self.client.set(key, value, ex=ttl)
        except Exception as e:
            log.warning("Redis set xatosi: %s", e)

    def delete(self, *keys: str) -> None:
        try:
            if keys:
                self.client.delete(*keys)
        except Exception as e:
            log.warning("Redis delete xatosi: %s", e)

    def clear(self) -> None:
        try:
            for k in self.client.scan_iter(match="easytalk:*"):
                self.client.delete(k)
        except Exception as e:
            log.warning("Redis clear xatosi: %s", e)


class Cache:
    def __init__(self, backend, name: str, prefix: str = "easytalk:"):
        self.backend = backend
        self.name = name  # "redis" yoki "memory"
        self.prefix = prefix

    def _k(self, key: str) -> str:
        return self.prefix + key

    def get(self, key: str) -> Optional[bytes]:
        return self.backend.get(self._k(key))

    def set(self, key: str, value: bytes, ttl: int = 300) -> None:
        self.backend.set(self._k(key), value, ttl)

    def get_json(self, key: str) -> Optional[Any]:
        raw = self.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def set_json(self, key: str, value: Any, ttl: int = 300) -> None:
        self.set(key, json.dumps(value).encode(), ttl)

    def delete(self, *keys: str) -> None:
        self.backend.delete(*[self._k(k) for k in keys])

    def clear(self) -> None:
        self.backend.clear()


def build_cache() -> Cache:
    url = os.getenv("REDIS_URL")
    if url:
        try:
            import redis

            client = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
            client.ping()
            log.info("Kesh: Redis ulandi")
            return Cache(RedisBackend(client), "redis")
        except Exception as e:
            log.warning("Redis ulanmadi (%s). Xotiradagi keshga o'tildi.", e)
    log.info("Kesh: xotirada (Redis ishlatilmayapti)")
    return Cache(MemoryBackend(), "memory")


cache = build_cache()
