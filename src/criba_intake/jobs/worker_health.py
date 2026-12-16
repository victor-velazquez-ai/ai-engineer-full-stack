from __future__ import annotations

import os
import time

from redis import Redis

from criba_intake.jobs.worker import HEARTBEAT_KEY


MAXIMUM_AGE_SECONDS = 30


def main() -> int:
    client = Redis.from_url(os.environ.get("CRIBA_REDIS_URL", "redis://127.0.0.1:56379/0"))
    try:
        raw = client.get(HEARTBEAT_KEY)
    finally:
        client.close()
    if raw is None:
        return 1
    try:
        age = time.time() - float(raw)
    except (TypeError, ValueError):
        return 1
    return 0 if 0 <= age <= MAXIMUM_AGE_SECONDS else 1


if __name__ == "__main__":
    raise SystemExit(main())
