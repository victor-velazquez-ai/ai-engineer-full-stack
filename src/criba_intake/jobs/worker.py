from __future__ import annotations

import os
import threading
import time

from dramatiq.cli import main as dramatiq_main
from dramatiq.cli import make_argument_parser
from redis import Redis
from redis.exceptions import RedisError


HEARTBEAT_KEY = "criba:worker:latido"
HEARTBEAT_INTERVAL_SECONDS = 5


def _heartbeat(stop: threading.Event) -> None:
    client = Redis.from_url(os.environ.get("CRIBA_REDIS_URL", "redis://127.0.0.1:56379/0"))
    try:
        while not stop.is_set():
            try:
                client.set(HEARTBEAT_KEY, str(time.time()), ex=60)
            except RedisError:
                pass
            stop.wait(HEARTBEAT_INTERVAL_SECONDS)
    finally:
        client.close()


def main() -> int:
    stop = threading.Event()
    heartbeat = threading.Thread(target=_heartbeat, args=(stop,), name="worker-heartbeat", daemon=True)
    heartbeat.start()
    arguments = make_argument_parser().parse_args(
        ["criba_intake.jobs.actors", "--processes", "1", "--threads", "4"]
    )
    try:
        return int(dramatiq_main(arguments) or 0)
    finally:
        stop.set()
        heartbeat.join(timeout=HEARTBEAT_INTERVAL_SECONDS + 1)


if __name__ == "__main__":
    raise SystemExit(main())
