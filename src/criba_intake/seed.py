"""Carga las semillas sintéticas de FS2 en la base migrada."""

from __future__ import annotations

import asyncio

from criba_intake.persistence.seeds import seed_with_new_session


def main() -> None:
    asyncio.run(seed_with_new_session())
    print("Semillas FS2 cargadas · DATOS SINTÉTICOS")


if __name__ == "__main__":
    main()

