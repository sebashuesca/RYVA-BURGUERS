"""Store de intentos fallidos en Redis: contador con expiración fijada en el primer fallo."""

import redis

KEY_PREFIX = "ryva:login:fail:"


class RedisAttemptStore:
    def __init__(self, client: redis.Redis) -> None:
        self._client = client

    def failures(self, key: str) -> int:
        value = self._client.get(KEY_PREFIX + key)
        return int(value) if value else 0

    def record_failure(self, key: str, window_seconds: int) -> None:
        full_key = KEY_PREFIX + key
        if self._client.incr(full_key) == 1:
            self._client.expire(full_key, window_seconds)

    def reset(self, key: str) -> None:
        self._client.delete(KEY_PREFIX + key)
