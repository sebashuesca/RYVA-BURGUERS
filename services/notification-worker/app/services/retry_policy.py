"""Política de reintentos de entrega (independiente del transporte)."""

MAX_DELAY_SECONDS = 10.0


def backoff_delay(attempt: int, base_backoff: float, retry_after: float = 0.0) -> float:
    """Backoff exponencial (`attempt` empieza en 1) que respeta `retry_after`, con tope de 10 s."""
    exponential = base_backoff * (2 ** (attempt - 1))
    return min(MAX_DELAY_SECONDS, max(retry_after, exponential))
