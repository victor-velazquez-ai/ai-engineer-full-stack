from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal


INPUT_PRICE_PER_MILLION = Decimal("0.10")
CACHED_INPUT_PRICE_PER_MILLION = Decimal("0.01")
OUTPUT_PRICE_PER_MILLION = Decimal("0.50")
MAX_CALL_RESERVATION_USD = Decimal("0.0035")
MILLION = Decimal("1000000")


class CostLimitExceeded(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> Decimal:
        uncached = max(0, self.input_tokens - self.cached_input_tokens)
        return (
            Decimal(uncached) * INPUT_PRICE_PER_MILLION
            + Decimal(self.cached_input_tokens) * CACHED_INPUT_PRICE_PER_MILLION
            + Decimal(self.output_tokens) * OUTPUT_PRICE_PER_MILLION
        ) / MILLION


class CostLedger:
    """Ledger append-only; reserva antes de permitir cada llamada real."""

    def __init__(self, path: Path, limit_usd: Decimal) -> None:
        self.path = path
        self.limit_usd = limit_usd
        self._lock = threading.Lock()

    def reserve(self, operation: Literal["extract", "stream"]) -> str:
        with self._lock:
            state = self._state()
            projected = state["spent"] + state["reserved"] + MAX_CALL_RESERVATION_USD
            if projected > self.limit_usd:
                raise CostLimitExceeded("La siguiente llamada excedería el tope del curso.")
            call_id = str(uuid.uuid4())
            self._append(
                {
                    "event": "reserved",
                    "call_id": call_id,
                    "operation": operation,
                    "reserved_usd": str(MAX_CALL_RESERVATION_USD),
                    "timestamp_utc": _now(),
                }
            )
            return call_id

    def complete(self, call_id: str, usage: Usage, model_id: str) -> Decimal:
        with self._lock:
            cost = usage.cost_usd
            state = self._state()
            spent_without_reservation = state["spent"]
            if spent_without_reservation + cost > self.limit_usd:
                raise CostLimitExceeded("El usage reportado excede el tope del curso.")
            self._append(
                {
                    "event": "completed",
                    "call_id": call_id,
                    "model_id": model_id,
                    "input_tokens": usage.input_tokens,
                    "cached_input_tokens": usage.cached_input_tokens,
                    "output_tokens": usage.output_tokens,
                    "cost_usd": str(cost),
                    "timestamp_utc": _now(),
                }
            )
            return cost

    def fail(self, call_id: str, error_type: str) -> None:
        with self._lock:
            self._append(
                {
                    "event": "failed",
                    "call_id": call_id,
                    "error_type": error_type,
                    "timestamp_utc": _now(),
                }
            )

    def snapshot(self) -> dict[str, str | int]:
        state = self._state()
        return {
            "completed_calls": state["completed_calls"],
            "failed_calls": state["failed_calls"],
            "open_reservations": state["open_reservations"],
            "spent_usd": str(state["spent"]),
            "reserved_usd": str(state["reserved"]),
            "limit_usd": str(self.limit_usd),
        }

    def _events(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _state(self) -> dict[str, Any]:
        reservations: dict[str, Decimal] = {}
        spent = Decimal("0")
        completed_calls = 0
        failed_calls = 0
        for event in self._events():
            call_id = event["call_id"]
            if event["event"] == "reserved":
                reservations[call_id] = Decimal(event["reserved_usd"])
            elif event["event"] == "completed":
                reservations.pop(call_id, None)
                spent += Decimal(event["cost_usd"])
                completed_calls += 1
            elif event["event"] == "failed":
                reservations.pop(call_id, None)
                failed_calls += 1
        return {
            "spent": spent,
            "reserved": sum(reservations.values(), Decimal("0")),
            "open_reservations": len(reservations),
            "completed_calls": completed_calls,
            "failed_calls": failed_calls,
        }

    def _append(self, event: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def usage_from_response(response_usage: Any) -> Usage:
    input_tokens = int(getattr(response_usage, "input_tokens", 0) or 0)
    output_tokens = int(getattr(response_usage, "output_tokens", 0) or 0)
    details = getattr(response_usage, "input_tokens_details", None)
    cached = int(getattr(details, "cached_tokens", 0) or 0)
    return Usage(input_tokens=input_tokens, cached_input_tokens=cached, output_tokens=output_tokens)


def _now() -> str:
    return datetime.now(UTC).isoformat()
