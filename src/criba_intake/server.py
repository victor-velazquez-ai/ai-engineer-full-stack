"""Arranque local compatible con psycopg async en Windows."""

from __future__ import annotations

import asyncio


def main() -> None:
    import uvicorn

    config = uvicorn.Config(
        "criba_intake.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )
    server = uvicorn.Server(config)
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    main()
