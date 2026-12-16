from __future__ import annotations

from dataclasses import dataclass, field


class RateLimitedError(Exception):
    def __init__(self, retry_after_seconds: float) -> None:
        super().__init__("429 Too Many Requests · SIMULACIÓN")
        self.retry_after_seconds = retry_after_seconds


@dataclass(slots=True)
class FakeRateLimitedProvider:
    """Proveedor local determinista; nunca llama a OpenAI ni a la red externa."""

    failures: dict[str, int] = field(default_factory=dict)
    calls: dict[str, int] = field(default_factory=dict)
    retry_after_seconds: float = 1.0

    def extract(self, cv_id: str) -> dict[str, str]:
        attempt = self.calls.get(cv_id, 0) + 1
        self.calls[cv_id] = attempt
        if attempt <= self.failures.get(cv_id, 0):
            raise RateLimitedError(self.retry_after_seconds)
        return {"cv_id": cv_id, "result": "synthetic-profile", "label": "CV SINTÉTICO"}


def retry_wait_ms(attempt: int, retry_after_seconds: float, *, base_ms: int = 1000, cap_ms: int = 5000) -> int:
    """max(Retry-After, base×2^(intento−1)+jitter) con jitter reproducible."""

    jitter_ms = 400 * (2 ** (attempt - 1))
    exponential = min(cap_ms, base_ms * (2 ** (attempt - 1)) + jitter_ms)
    return max(round(retry_after_seconds * 1000), exponential)

