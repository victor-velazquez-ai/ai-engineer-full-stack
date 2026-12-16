"""Operaciones de publicación recuperables para archivos de capa."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable


def promote_directories(publications: Iterable[tuple[Path, Path]]) -> None:
    """Promueve varias capas como una unidad y restaura todas ante un fallo."""
    pairs = list(publications)
    backups: list[tuple[Path, Path]] = []
    promoted: list[tuple[Path, Path]] = []
    try:
        for staged, target in pairs:
            backup = target.with_name(f".{target.name}.previous")
            if backup.exists():
                shutil.rmtree(backup)
            if target.exists():
                target.replace(backup)
                backups.append((backup, target))
            staged.replace(target)
            promoted.append((target, staged))
    except BaseException:
        for target, _staged in reversed(promoted):
            if target.exists():
                shutil.rmtree(target)
        for backup, target in reversed(backups):
            if backup.exists():
                backup.replace(target)
        raise
    # Sólo cuando todas las capas quedaron publicadas se borran los respaldos.
    for backup, _target in backups:
        if backup.exists():
            shutil.rmtree(backup)
