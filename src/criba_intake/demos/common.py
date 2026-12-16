from __future__ import annotations

import hashlib
import importlib.metadata
import json
import base64
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

import uvicorn
from fastapi.testclient import TestClient

from criba_intake.api.dependencies import reset_dependencies
from criba_intake.core.config import REPO_ROOT, Settings
from criba_intake.main import app
from criba_intake.providers.ledger import CostLedger


SEED = 20261215
VERSIONS = ["fastapi", "pydantic", "uvicorn", "httpx", "pytest", "openai", "python-multipart"]
RELEVANT_HEADERS = {"content-type", "www-authenticate", "x-request-id", "cache-control", "x-accel-buffering"}


class CapturePackage:
    def __init__(self, lesson_id: str, destination: Path, command: str) -> None:
        self.lesson_id = lesson_id
        self.destination = destination.resolve()
        self.command = command
        self.started_ns = time.perf_counter_ns()
        self.timestamp_utc = datetime.now(UTC).isoformat()
        self.destination.mkdir(parents=True, exist_ok=True)

    def json(self, filename: str, payload: Any) -> None:
        (self.destination / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    def text(self, filename: str, value: str) -> None:
        (self.destination / filename).write_text(value.rstrip() + "\n", encoding="utf-8", newline="\n")

    def finish(
        self,
        stdout: str,
        *,
        provider: str = "fake",
        model_id: str = "fake-sha256-v1",
        cost_usd: str = "0",
        latency_ns: int | None = None,
        limits: dict[str, Any] | None = None,
    ) -> None:
        duration_ns = time.perf_counter_ns() - self.started_ns
        measured_latency_ns = duration_ns if latency_ns is None else latency_ns
        self.text("command.txt", self.command)
        self.text("stdout.txt", stdout)
        self.text("stdout.ansi", stdout)
        self.text("stderr.txt", "")
        run = {
            "schema_version": 1,
            "lesson_id": self.lesson_id,
            "timestamp_utc": self.timestamp_utc,
            "command": self.command,
            "git_commit": _git("rev-parse", "HEAD"),
            "git_tag": _exact_tag(),
            "git_dirty": bool(_git("status", "--porcelain")),
            "python_version": sys.version.split()[0],
            "package_versions": {name: importlib.metadata.version(name) for name in VERSIONS},
            "model": {
                "provider": provider,
                "id": model_id,
                "simulation": provider == "fake",
            },
            "cost": {
                "currency": "USD",
                "exact": cost_usd,
                "display": f"US${float(cost_usd):.6f}",
            },
            "latency_ns": measured_latency_ns,
            "duration_ns": duration_ns,
            "seed": SEED,
            "limits": limits or _default_limits(),
            "display": {
                "latency_ms": f"{measured_latency_ns / 1_000_000:.2f} ms",
                "duration_seconds": f"{duration_ns / 1_000_000_000:.2f} s",
            },
        }
        self.json("run.json", run)
        self._manifest()
        _assert_no_secret(self.destination)
        print(stdout.rstrip())

    def _manifest(self) -> None:
        files = []
        package_hasher = hashlib.sha256()
        for path in sorted(self.destination.iterdir(), key=lambda item: item.name):
            if not path.is_file() or path.name == "manifest.json":
                continue
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            files.append({"path": path.name, "bytes": len(content), "sha256": digest})
            package_hasher.update(path.name.encode("utf-8"))
            package_hasher.update(bytes.fromhex(digest))
        self.json("manifest.json", {"schema_version": 1, "files": files, "package_sha256": package_hasher.hexdigest()})


def command_for(module: str, capture_dir: Path, provider: str | None = None) -> str:
    command = f'uv run --frozen python -m criba_intake.demos.{module}'
    if provider:
        command += f" --provider {provider}"
    return command + f' --capture-dir "{capture_dir.resolve()}"'


def traced_request(
    client: Any,
    method: str,
    path: str,
    *,
    request_id: str,
    request_summary: dict[str, Any] | None = None,
    **kwargs: Any,
) -> tuple[Any, dict[str, Any]]:
    headers = dict(kwargs.pop("headers", {}))
    headers["X-Request-ID"] = request_id
    started_ns = time.perf_counter_ns()
    response = client.request(method, path, headers=headers, **kwargs)
    latency_ns = time.perf_counter_ns() - started_ns
    trace = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "method": method.upper(),
        "path": path,
        "status_code": response.status_code,
        "request": request_summary or {"body": "none"},
        "response_headers": {
            key.lower(): value
            for key, value in response.headers.items()
            if key.lower() in RELEVANT_HEADERS
        },
        "response_body_summary": _body_summary(response),
        "latency_ns": latency_ns,
        "display": {"latency_ms": f"{latency_ns / 1_000_000:.2f} ms"},
    }
    return response, trace


def test_client() -> TestClient:
    reset_dependencies()
    app.dependency_overrides.clear()
    return TestClient(app)


@contextmanager
def actual_http_server(*, reset_state: bool = True) -> Iterator[str]:
    if reset_state:
        reset_dependencies()
    app.dependency_overrides.clear()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None
    thread = threading.Thread(target=server.run, name="fs1-capture-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.01)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=2)
        raise RuntimeError("uvicorn no arrancó para la captura")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        reset_dependencies()


def capture_sse_arrivals(base_url: str, path: str, auth: tuple[str, str]) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    previous_ns = 0
    started_ns = time.perf_counter_ns()
    port = int(base_url.rsplit(":", 1)[1])
    token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode("utf-8")).decode("ascii")
    request = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Authorization: Basic {token}\r\n"
        "X-Request-ID: capture-sse\r\n"
        "Accept: text/event-stream\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    with socket.create_connection(("127.0.0.1", port), timeout=10) as client_socket:
        client_socket.sendall(request)
        buffer = b""
        while b"\r\n\r\n" not in buffer:
            buffer += client_socket.recv(4096)
        raw_headers, buffer = buffer.split(b"\r\n\r\n", 1)
        header_lines = raw_headers.decode("latin-1").split("\r\n")
        status_code = int(header_lines[0].split()[1])
        all_headers = {
            key.strip().lower(): value.strip()
            for line in header_lines[1:]
            for key, value in [line.split(":", 1)]
        }
        headers = {key: value for key, value in all_headers.items() if key in RELEVANT_HEADERS}
        while True:
            while b"\r\n" not in buffer:
                incoming = client_socket.recv(4096)
                if not incoming:
                    break
                buffer += incoming
            if b"\r\n" not in buffer:
                break
            size_line, buffer = buffer.split(b"\r\n", 1)
            size = int(size_line.split(b";", 1)[0], 16)
            if size == 0:
                break
            while len(buffer) < size + 2:
                buffer += client_socket.recv(4096)
            payload, buffer = buffer[:size], buffer[size + 2 :]
            arrival_ns = time.perf_counter_ns() - started_ns
            normalized = payload.decode("utf-8").replace("\r\n", "\n")
            for frame in normalized.split("\n\n"):
                if not frame.strip():
                    continue
                current: dict[str, Any] = {}
                for line in frame.split("\n"):
                    if line.startswith("event: "):
                        current["event"] = line.removeprefix("event: ")
                    elif line.startswith("data: "):
                        current["data"] = json.loads(line.removeprefix("data: "))
                current["arrival_offset_ns"] = arrival_ns
                current["delta_since_previous_ns"] = arrival_ns - previous_ns
                current["display"] = {"arrival_ms": f"{arrival_ns / 1_000_000:.2f} ms"}
                events.append(current)
                previous_ns = arrival_ns
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "method": "GET",
        "path": path,
        "status_code": status_code,
        "response_headers": headers,
        "clock": "perf_counter_ns at the receiving client",
        "events": events,
    }


def ledger_snapshot() -> dict[str, str | int]:
    settings = Settings.from_env()
    return CostLedger(settings.ledger_path, settings.cost_limit_usd).snapshot()


def _body_summary(response: Any) -> dict[str, Any]:
    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        body = response.json()
        if isinstance(body, dict):
            selected = {key: body[key] for key in ("id", "cv_id", "tenant_id", "code", "message", "status", "model_mode") if key in body}
            if "profile" in body and isinstance(body["profile"], dict):
                selected["profile"] = {"full_name": body["profile"].get("full_name"), "fields": sorted(body["profile"])}
            return {"type": "json", "keys": sorted(body), "selected": selected}
        return {"type": "json", "items": len(body) if isinstance(body, list) else 1}
    if content_type.startswith("text/event-stream"):
        return {"type": "sse", "bytes": len(response.content)}
    return {"type": content_type or "unknown", "bytes": len(response.content)}


def _default_limits() -> dict[str, Any]:
    return {
        "pdf_max_bytes": 2 * 1024 * 1024,
        "course_cost_limit_usd": "1.50",
        "model_input_tokens_per_call": 30000,
        "model_output_tokens_per_call": 1000,
        "data_label": "CV SINTÉTICO · CASO FICTICIO",
    }


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True).stdout.strip()


def _exact_tag() -> str | None:
    result = subprocess.run(
        ["git", "describe", "--tags", "--exact-match"],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or None


def _assert_no_secret(destination: Path) -> None:
    for path in destination.iterdir():
        if path.is_file() and path.suffix.lower() not in {".webm", ".png"}:
            content = path.read_text(encoding="utf-8", errors="ignore")
            if "sk-" in content or ("OPENAI_" + "API_KEY=") in content:
                raise RuntimeError(f"Posible secreto en {path.name}")
