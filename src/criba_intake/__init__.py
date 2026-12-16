"""Criba Intake, caso docente completamente ficticio."""

from __future__ import annotations

import asyncio
import sys


if sys.platform == "win32":
    # psycopg async requiere un selector; Windows usa Proactor por defecto.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

__version__ = "0.1.0"
