"""Puerto de salida de notificaciones. El outbox solo depende de este contrato."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class SendResult:
    sent: bool
    retryable: bool
    detail: str
    retry_after: float = 0.0


class NotificationSender(Protocol):
    channel: str

    def send(self, text: str, reply_markup: dict[str, Any] | None) -> SendResult: ...

    def redact(self, text: str) -> str: ...

    def close(self) -> None: ...
