"""Store de intentos en Redis: reserva atómica con expiración fijada en el primer intento de la ventana."""

import redis

KEY_PREFIX = "ryva:login:fail:"


class RedisAttemptStore:
    def __init__(self, client: redis.Redis) -> None:
        self._client = client

    def register_attempt(self, key: str, window_seconds: int) -> int:
        """
        MULTI: `SET key 0 EX window NX` + `INCR key`. La clave nunca queda sin expiración y el
        total devuelto (incluido este intento) es el que decide, sin lectura previa que pueda competir.
        """
        full_key = KEY_PREFIX + key
        pipe = self._client.pipeline(transaction=True)
        pipe.set(full_key, 0, ex=window_seconds, nx=True)
        pipe.incr(full_key)
        _, count = pipe.execute()
        return int(count)

    def ttl_seconds(self, key: str) -> int | None:
        """Segundos que faltan para que expire la ventana; None si la clave no existe o no expira."""
        remaining = int(self._client.ttl(KEY_PREFIX + key))
        return remaining if remaining > 0 else None

    def reset(self, key: str) -> None:
        self._client.delete(KEY_PREFIX + key)
