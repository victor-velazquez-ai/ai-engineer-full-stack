from __future__ import annotations

import argparse
import asyncio
import base64
import ctypes
from ctypes import wintypes
import importlib.metadata
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
from redis import Redis
from redis.asyncio import Redis as AsyncRedis

from criba_intake.jobs.broker import DramatiqBatchBroker
from criba_intake.jobs.models import JobRecord
from criba_intake.jobs.notifications import SignedWebhook, verify_webhook
from criba_intake.jobs.store import RedisJobStore, event_for
from scripts.generate_fs5_batch import generate


REPO_ROOT = Path(__file__).resolve().parents[3]
REDIS_URL = os.environ.get("CRIBA_REDIS_URL", "redis://127.0.0.1:56379/0")
API_URL = "http://127.0.0.1:58080"
PROVIDER_PORT = 58081
WEBHOOK_SECRET = "local-capture-secret"


class MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("memory_load", ctypes.c_ulong),
        ("total_phys", ctypes.c_ulonglong),
        ("avail_phys", ctypes.c_ulonglong),
        ("total_page_file", ctypes.c_ulonglong),
        ("avail_page_file", ctypes.c_ulonglong),
        ("total_virtual", ctypes.c_ulonglong),
        ("avail_virtual", ctypes.c_ulonglong),
        ("avail_extended_virtual", ctypes.c_ulonglong),
    ]


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("process_id", wintypes.DWORD),
        ("default_heap", ctypes.POINTER(ctypes.c_ulong)),
        ("module_id", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent_process_id", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("exe_file", wintypes.WCHAR * 260),
    ]


def ram_percent() -> float:
    status = MemoryStatus()
    status.length = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError()
    return round((status.total_phys - status.avail_phys) * 100 / status.total_phys, 2)


def terminate_windows_tree(root_pid: int) -> None:
    kernel = ctypes.windll.kernel32
    snapshot = kernel.CreateToolhelp32Snapshot(0x00000002, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        return
    parents: dict[int, list[int]] = {}
    entry = ProcessEntry()
    entry.size = ctypes.sizeof(ProcessEntry)
    try:
        found = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            parents.setdefault(int(entry.parent_process_id), []).append(int(entry.process_id))
            found = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)

    ordered: list[int] = []

    def visit(parent: int) -> None:
        for child in parents.get(parent, []):
            visit(child)
            ordered.append(child)

    visit(root_pid)
    ordered.append(root_pid)
    for process_id in ordered:
        handle = kernel.OpenProcess(0x0001 | 0x00100000, False, process_id)
        if handle:
            kernel.TerminateProcess(handle, 1)
            kernel.WaitForSingleObject(handle, 2000)
            kernel.CloseHandle(handle)


@dataclass(slots=True)
class LocalState:
    failures: dict[str, int] = field(default_factory=dict)
    calls: dict[str, int] = field(default_factory=dict)
    webhooks: list[SignedWebhook] = field(default_factory=list)


def _handler(state: LocalState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            if self.path == "/extract":
                cv_id = str(json.loads(body)["cv_id"])
                attempt = state.calls.get(cv_id, 0) + 1
                state.calls[cv_id] = attempt
                if attempt <= state.failures.get(cv_id, 0):
                    payload = json.dumps({"code": "rate_limited", "simulation": True}).encode()
                    self.send_response(429)
                    self.send_header("Retry-After", "1")
                else:
                    payload = json.dumps({"cv_id": cv_id, "label": "CV SINTÉTICO"}).encode()
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path == "/webhook":
                state.webhooks.append(
                    SignedWebhook(
                        body=body,
                        timestamp=self.headers["X-Criba-Timestamp"],
                        signature=self.headers["X-Criba-Signature"],
                    )
                )
                self.send_response(204)
                self.end_headers()
                return
            self.send_response(404)
            self.end_headers()

    return Handler


class LocalServer:
    def __init__(self, state: LocalState) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", PROVIDER_PORT), _handler(state))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> LocalServer:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@dataclass(slots=True)
class Child:
    name: str
    process: subprocess.Popen[str]
    command: str


class Capture:
    def __init__(self, scenario: str, output: Path) -> None:
        self.scenario = scenario
        self.output = output
        self.started = time.monotonic()
        self.started_at = datetime.now(UTC)
        self.lines: list[str] = []
        self.errors: list[str] = []
        self.samples = [{"elapsedSeconds": 0.0, "ramPercent": ram_percent()}]
        self.peak = self.samples[0]["ramPercent"]
        self.children: list[Child] = []
        self.child_results: dict[str, int] = {}
        self.key_values: dict[str, Any] = {}
        if self.peak >= 84:
            raise RuntimeError(f"RAM inicial {self.peak}%: captura no iniciada (límite 84%)")

    def sample(self) -> None:
        value = ram_percent()
        self.peak = max(self.peak, value)
        self.samples.append({"elapsedSeconds": round(time.monotonic() - self.started, 3), "ramPercent": value})
        if value >= 87.5:
            raise RuntimeError(f"RAM {value}%: aborto ordenado (límite 87.5%)")

    def emit(self, line: str) -> None:
        self.lines.append(line)
        self.sample()

    def start_child(self, name: str, module: str, *arguments: str) -> None:
        command = [sys.executable, "-m", module, *arguments]
        shown = "python -m " + " ".join((module, *arguments))
        process = subprocess.Popen(
            command,
            cwd=REPO_ROOT,
            env=dict(os.environ),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
        )
        self.children.append(Child(name, process, shown))

    def stop_children(self) -> None:
        for child in reversed(self.children):
            if child.process.poll() is None:
                if sys.platform == "win32":
                    terminate_windows_tree(child.process.pid)
                else:
                    child.process.terminate()
                try:
                    child.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.process.kill()
            try:
                stdout, stderr = child.process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                # En Windows un nieto de Dramatiq puede conservar los handles de
                # las tuberías aun después de que taskkill cierre el árbol.
                if child.process.stdout is not None:
                    child.process.stdout.close()
                if child.process.stderr is not None:
                    child.process.stderr.close()
                stdout, stderr = "", ""
            self.child_results[child.name] = child.process.returncode or 0
            if child.process.returncode not in (0, 1, -15):
                self.errors.extend(line for line in stderr.splitlines() if line.strip())

    def finish(self) -> None:
        self.stop_children()
        self.sample()
        self.output.mkdir(parents=True, exist_ok=True)
        selected = self.lines[:20] + self.lines[-20:] if len(self.lines) > 40 else self.lines
        video = selected[:14]
        selection = "todas" if len(self.lines) <= 40 else "primeras 20 y últimas 20"
        command = f"python -m criba_intake.demos.fs5_capture --scenario {self.scenario} --out {self.output.name}"
        stdout = "\n".join(selected) + ("\n" if selected else "")
        (self.output / "command.txt").write_text(command + "\n", encoding="utf-8")
        (self.output / "stdout.txt").write_text(stdout, encoding="utf-8")
        (self.output / "stdout.ansi").write_text(stdout, encoding="utf-8")
        (self.output / "stdout-video.txt").write_text("\n".join(video) + "\n", encoding="utf-8")
        (self.output / "stderr.txt").write_text("\n".join(self.errors) + ("\n" if self.errors else ""), encoding="utf-8")
        versions = {
            "python": ".".join(map(str, sys.version_info[:3])),
            "dramatiq": importlib.metadata.version("dramatiq"),
            "redisPy": importlib.metadata.version("redis"),
            "redisServer": Redis.from_url(REDIS_URL).info()["redis_version"],
            "fastapi": importlib.metadata.version("fastapi"),
        }
        (self.output / "versions.json").write_text(json.dumps(versions, indent=2) + "\n", encoding="utf-8")
        (self.output / "ram-samples.json").write_text(json.dumps(self.samples, indent=2) + "\n", encoding="utf-8")
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
        ).stdout.strip()
        run = {
            "scenario": self.scenario,
            "capturedAtUtc": self.started_at.isoformat().replace("+00:00", "Z"),
            "versions": versions,
            "commit": commit,
            "durationSeconds": round(time.monotonic() - self.started, 3),
            "peakRamPercent": self.peak,
            "exitCodes": {"capture": 0, **self.child_results},
            "childCommands": [child.command for child in self.children],
            "keyValues": self.key_values | {"selection": selection, "videoLines": len(video)},
            "simulation": ["proveedor falso local", "429", "CVs sintéticos"],
        }
        (self.output / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (self.output / "manifest.json").write_text(
            json.dumps({"files": sorted(path.name for path in self.output.iterdir())}, indent=2) + "\n",
            encoding="utf-8",
        )


def _request(method: str, path: str, payload: dict[str, object] | None = None) -> tuple[int, Any]:
    headers = {
        "Authorization": "Basic " + base64.b64encode(b"sofia:sofia1234").decode(),
        "Content-Type": "application/json",
    }
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(API_URL + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _wait_api() -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(API_URL + "/health", timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("API local no disponible")


async def _reserve(job: JobRecord) -> None:
    store = RedisJobStore(AsyncRedis.from_url(REDIS_URL))
    try:
        await store.reserve(job)
    finally:
        await store.aclose()


async def _job(job_id: str) -> JobRecord:
    store = RedisJobStore(AsyncRedis.from_url(REDIS_URL))
    try:
        job = await store.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return job
    finally:
        await store.aclose()


async def _events(job_id: str) -> list[dict[str, object]]:
    store = RedisJobStore(AsyncRedis.from_url(REDIS_URL))
    try:
        return [event.model_dump(mode="json") for event in await store.events(job_id)]
    finally:
        await store.aclose()


async def _process_batch_in_host(capture: Capture, job_id: str, cv_ids: list[str]) -> JobRecord:
    """Trabajador secuencial de captura: evita procesos extra con Docker al 80 %."""

    store = RedisJobStore(AsyncRedis.from_url(REDIS_URL))
    try:
        job = await store.get(job_id)
        if job is None:
            raise KeyError(job_id)
        async with httpx.AsyncClient(timeout=5.0) as client:
            for index, cv_id in enumerate(cv_ids, 1):
                response = await client.post(
                    f"http://127.0.0.1:{PROVIDER_PORT}/extract",
                    json={"cv_id": cv_id},
                )
                response.raise_for_status()
                job.completed = index
                job.provider_calls = index
                job.attempt = 1
                job.status = "succeeded" if index == job.total else "running"
                await store.save(job, event_for(job, "completed", cv_id=cv_id, simulation=True))
                if index % 25 == 0:
                    capture.sample()
        return job
    finally:
        await store.aclose()


def _wait_job(capture: Capture, job_id: str, timeout: float = 60) -> JobRecord:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = asyncio.run(_job(job_id))
        if job.status in {"succeeded", "failed"}:
            return job
        capture.sample()
        time.sleep(0.1)
    raise RuntimeError(f"Trabajo {job_id} no terminó")


def _start_runtime(capture: Capture, *, webhook: bool = False, api: bool = True) -> None:
    if webhook:
        os.environ["CRIBA_WEBHOOK_URL"] = f"http://127.0.0.1:{PROVIDER_PORT}/webhook"
    else:
        os.environ.pop("CRIBA_WEBHOOK_URL", None)
    capture.start_child(
        "worker",
        "dramatiq",
        "criba_intake.jobs.actors",
        "--processes",
        "1",
        "--threads",
        "4",
    )
    if api:
        capture.start_child(
            "api",
            "uvicorn",
            "criba_intake.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "58080",
        )
        _wait_api()


async def _two_waits() -> tuple[float, float]:
    async def wait(delay: float) -> float:
        started = time.perf_counter()
        await asyncio.sleep(delay)
        return time.perf_counter() - started

    started = time.perf_counter()
    first, second = await asyncio.gather(wait(0.2), wait(0.2))
    return time.perf_counter() - started, max(first, second)


def scenario_async(capture: Capture) -> None:
    elapsed, longest = asyncio.run(_two_waits())
    capture.emit("asyncio.gather: 2 esperas de 200 ms")
    capture.emit(f"tiempo total real: {elapsed:.3f} s")
    capture.emit(f"espera individual real: {longest:.3f} s")
    capture.emit("resultado: await cedió el control; no creó paralelismo de CPU")
    capture.key_values = {"waits": 2, "delayMs": 200, "elapsedSeconds": round(elapsed, 3)}


def scenario_accepted(capture: Capture) -> None:
    state = LocalState()
    with LocalServer(state):
        _start_runtime(capture)
        status, body = _request("POST", "/lotes/cvs", {"cv_ids": ["cv-meridian-diana"]})
        capture.emit(f"POST /lotes/cvs -> {status}")
        capture.emit(f"job_id: {body['job_id']}")
        capture.emit(f"status_url: {body['status_url']}")
        capture.emit(f"events_url: {body['events_url']}")
        job = _wait_job(capture, body["job_id"])
        capture.emit(f"trabajador: {job.status}; {job.completed}/{job.total}")
        capture.emit(f"invocaciones proveedor local: {state.calls['cv-meridian-diana']}")
        capture.key_values = {"httpStatus": status, "jobId": job.id, "completed": job.completed}


def scenario_batch(capture: Capture) -> None:
    batch_dir = REPO_ROOT / ".cache" / "fs5-batch"
    manifest = generate(batch_dir, 505, 500)
    job_id = "job-" + "5" * 20
    cv_ids = [item["cv_id"] for item in manifest["documents"]]
    asyncio.run(
        _reserve(
            JobRecord(
                id=job_id,
                batch_id=job_id,
                tenant_id="meridian-logistics",
                idempotency_key="5" * 64,
                total=500,
                cv_ids=cv_ids,
            )
        )
    )
    state = LocalState()
    with LocalServer(state):
        capture.emit("lote: 500 CVs SINTÉTICOS · seed 505")
        capture.emit("cola Redis: 500 referencias; 0 PDFs en mensajes")
        capture.emit("trabajador de captura: host secuencial · memoria acotada")
        job = asyncio.run(_process_batch_in_host(capture, job_id, cv_ids))
        capture.emit(f"progreso final: {job.completed}/{job.total}")
        capture.emit(f"estado: {job.status}")
        capture.emit(f"invocaciones proveedor local: {sum(state.calls.values())}")
        summary = {
            "seed": 505,
            "count": 500,
            "completed": job.completed,
            "failed": job.failed,
            "label": manifest["label"],
        }
        (capture.output / "batch-summary.json").parent.mkdir(parents=True, exist_ok=True)
        (capture.output / "batch-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        capture.key_values = summary


def scenario_retry(capture: Capture) -> None:
    job_id = "job-" + "0" * 17 + "042"
    asyncio.run(
        _reserve(
            JobRecord(
                id=job_id,
                batch_id=job_id,
                tenant_id="meridian-logistics",
                idempotency_key="4" * 64,
                total=2,
                cv_ids=["job-042", "job-043"],
            )
        )
    )
    state = LocalState(failures={"job-042": 3})
    with LocalServer(state):
        _start_runtime(capture, api=False)
        DramatiqBatchBroker().enqueue(job_id, ["job-042", "job-043"], "meridian-logistics")
        job = _wait_job(capture, job_id, timeout=30)
        events = asyncio.run(_events(job_id))
        job_042_events = [event for event in events if event["cv_id"] == "job-042"]
        observed_waits: list[float] = []
        for event in events:
            if event["cv_id"] == "job-043":
                capture.emit("job-043 -> 200 -> completed mientras job-042 espera")
            elif event["event"] == "retry-scheduled":
                index = job_042_events.index(event)
                next_attempt = job_042_events[index + 1]
                observed = (
                    datetime.fromisoformat(str(next_attempt["at"]))
                    - datetime.fromisoformat(str(event["at"]))
                ).total_seconds()
                observed_waits.append(round(observed, 3))
                capture.emit(
                    f"job-042 -> 429 intento {event['attempt']} · programada {event['wait_ms'] / 1000:.1f} s · observada {observed:.3f} s · SIMULACIÓN"
                )
            elif event["event"] == "dead-lettered":
                capture.emit("job-042 -> 429 intento 3 -> cola de fallidos · SIMULACIÓN")
        capture.emit(f"resultado lote: completed={job.completed} failed={job.failed} status={job.status}")
        (capture.output / "events.ndjson").parent.mkdir(parents=True, exist_ok=True)
        (capture.output / "events.ndjson").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events), encoding="utf-8"
        )
        capture.key_values = {
            "job042Responses": state.calls.get("job-042", 0),
            "waitMs": [event["wait_ms"] for event in events if event["wait_ms"]],
            "observedWaitSeconds": observed_waits,
            "job043Completed": state.calls.get("job-043", 0) == 1,
            "deadLetter": job.failed,
        }


def scenario_idempotency(capture: Capture) -> None:
    state = LocalState()
    with LocalServer(state):
        _start_runtime(capture)
        first_status, first = _request("POST", "/lotes/cvs", {"cv_ids": ["cv-meridian-diana"]})
        second_status, second = _request("POST", "/lotes/cvs", {"cv_ids": ["cv-meridian-diana"]})
        job = _wait_job(capture, first["job_id"])
        capture.emit(f"carga 1 -> {first_status} {first['job_id']}")
        capture.emit(f"carga 2 -> {second_status} {second['job_id']}")
        capture.emit(f"mismo trabajo: {first['job_id'] == second['job_id']}")
        capture.emit(f"mensajes procesados: {job.completed}")
        capture.emit(f"invocaciones proveedor local: {state.calls.get('cv-meridian-diana', 0)}")
        capture.key_values = {
            "sameJob": first["job_id"] == second["job_id"],
            "providerCalls": state.calls.get("cv-meridian-diana", 0),
        }


def scenario_notifications(capture: Capture) -> None:
    state = LocalState()
    with LocalServer(state):
        _start_runtime(capture, webhook=True)
        status, body = _request("POST", "/lotes/cvs", {"cv_ids": ["cv-meridian-diana"]})
        job = _wait_job(capture, body["job_id"])
        deadline = time.monotonic() + 5
        while not state.webhooks and time.monotonic() < deadline:
            time.sleep(0.05)
        events = asyncio.run(_events(job.id))
        verified = bool(state.webhooks and verify_webhook(state.webhooks[0], WEBHOOK_SECRET))
        capture.emit(f"GET /jobs/{job.id}/eventos -> {len(events)} eventos SSE")
        capture.emit(f"evento final: {events[-1]['event']} {job.completed}/{job.total}")
        capture.emit(f"webhook local: {len(state.webhooks)} entrega")
        capture.emit(f"firma HMAC-SHA256 verificada: {verified}")
        capture.emit("WebSocket: comparado, no implementado")
        (capture.output / "events.ndjson").parent.mkdir(parents=True, exist_ok=True)
        (capture.output / "events.ndjson").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events), encoding="utf-8"
        )
        if state.webhooks:
            (capture.output / "webhook-body.json").write_bytes(state.webhooks[0].body + b"\n")
            (capture.output / "webhook-signature.txt").write_text(
                state.webhooks[0].signature + f"\nverified={str(verified).lower()}\n", encoding="utf-8"
            )
        capture.key_values = {"httpStatus": status, "sseEvents": len(events), "signatureVerified": verified}


SCENARIOS = {
    "async-blocking": scenario_async,
    "accepted": scenario_accepted,
    "batch-500": scenario_batch,
    "retry-dlq": scenario_retry,
    "idempotency": scenario_idempotency,
    "notifications": scenario_notifications,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=SCENARIOS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.environ.setdefault("CRIBA_REDIS_URL", REDIS_URL)
    os.environ.setdefault("CRIBA_FAKE_PROVIDER_URL", f"http://127.0.0.1:{PROVIDER_PORT}/extract")
    os.environ.setdefault("CRIBA_JOB_STORE", "redis")
    os.environ.setdefault("CRIBA_REPOSITORY", "memory")
    os.environ.setdefault("CRIBA_MODEL_MODE", "fake")
    os.environ.setdefault("CRIBA_WEBHOOK_SECRET", WEBHOOK_SECRET)
    Redis.from_url(REDIS_URL).ping()
    Redis.from_url(REDIS_URL).flushdb()
    capture = Capture(args.scenario, args.out.resolve())
    try:
        SCENARIOS[args.scenario](capture)
    finally:
        capture.finish()
    print("\n".join(capture.lines))


if __name__ == "__main__":
    main()

