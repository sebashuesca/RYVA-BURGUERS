"""Política de reintentos para la entrega a Telegram."""

import httpx

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_DELAY_SECONDS = 10.0


def retry_after_seconds(response: httpx.Response) -> float:
    """Lee `Retry-After` (cabecera) o `parameters.retry_after` (cuerpo) de un 429."""
    header = response.headers.get("Retry-After")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass
    try:
        return max(0.0, float(response.json()["parameters"]["retry_after"]))
    except (ValueError, KeyError, TypeError):
        return 0.0


def backoff_delay(attempt: int, base_backoff: float, response: httpx.Response | None = None) -> float:
    """Backoff exponencial (`attempt` empieza en 1) respetando Retry-After, con tope de 10 s."""
    exponential = base_backoff * (2 ** (attempt - 1))
    hinted = retry_after_seconds(response) if response is not None and response.status_code == 429 else 0.0
    return min(MAX_DELAY_SECONDS, max(hinted, exponential))
