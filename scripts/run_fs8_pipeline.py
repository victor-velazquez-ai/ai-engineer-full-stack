"""Ejecuta de extremo a extremo la canalización local y sintética de FS8."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # permite correrlo como archivo
from scripts.generate_fs8_raw import generate  # noqa: E402
from criba_intake.data_pipeline.layers import run_pipeline  # noqa: E402


def run(root: Path) -> dict[str, object]:
    raw = root / "raw"
    paths = sorted(raw.glob("*.jsonl"))
    if not paths:
        paths = generate(raw)
    return run_pipeline(paths, root)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.root)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
