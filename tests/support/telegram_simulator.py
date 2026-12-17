"""Simulador HTTP local de Telegram Bot API para pruebas de Outbox, 429/5xx y Webhooks."""

from collections import deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any


@dataclass
class RecordedTelegramRequest:
    path: str
    body: dict[str, Any]
    status_returned: int
    headers: dict[str, str]


@dataclass
class QueuedResponse:
    status_code: int
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)
    delay_seconds: float = 0.0


class TelegramBotSimulator:
    """Servidor HTTP local liviano que simula sendMessage y permite inyectar fallos."""

    def __init__(self, expected_bot_token: str | None = None) -> None:
        self.expected_bot_token = expected_bot_token
        self.requests: list[RecordedTelegramRequest] = []
        self._queue: deque[QueuedResponse] = deque()
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address
        return f"http://{host}:{port}"

    def enqueue_responses(self, responses: list[QueuedResponse]) -> None:
        with self._lock:
            self._queue.extend(responses)

    def _next_response(self) -> QueuedResponse:
        with self._lock:
            if self._queue:
                return self._queue.popleft()
        return QueuedResponse(status_code=200, body={"ok": True, "result": {"message_id": 100}})

    def _record(self, req: RecordedTelegramRequest) -> None:
        with self._lock:
            self.requests.append(req)

    def start(self) -> "TelegramBotSimulator":
        sim = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:
                    parsed = {}

                if sim.expected_bot_token:
                    expected_path = f"/bot{sim.expected_bot_token}/sendMessage"
                    if self.path != expected_path:
                        resp = QueuedResponse(
                            status_code=401,
                            body={"ok": False, "description": "Unauthorized"},
                        )
                    else:
                        resp = sim._next_response()
                else:
                    resp = sim._next_response()

                if resp.delay_seconds > 0:
                    time.sleep(resp.delay_seconds)

                sim._record(
                    RecordedTelegramRequest(
                        path=self.path,
                        body=parsed,
                        status_returned=resp.status_code,
                        headers=dict(self.headers),
                    )
                )

                payload_bytes = json.dumps(resp.body).encode("utf-8")
                self.send_response(resp.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload_bytes)))
                for hk, hv in resp.headers.items():
                    self.send_header(hk, hv)
                self.end_headers()
                self.wfile.write(payload_bytes)

            def log_message(self, format, *args):
                # Silencia logs estándar HTTP durante pytest
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def __enter__(self) -> "TelegramBotSimulator":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()

    @staticmethod
    def build_callback_update(
        action_data: str,
        *,
        chat_id: str,
        from_id: str,
        secret_token: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        payload = {
            "update_id": 10001,
            "callback_query": {
                "id": "cbq-1",
                "from": {"id": int(from_id) if from_id.isdigit() else from_id},
                "message": {"chat": {"id": int(chat_id) if chat_id.isdigit() else chat_id}},
                "data": action_data,
            },
        }
        headers = {}
        if secret_token is not None:
            headers["X-Telegram-Bot-Api-Secret-Token"] = secret_token
        return payload, headers
