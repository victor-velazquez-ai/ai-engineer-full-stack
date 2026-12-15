import asyncio
from pathlib import Path

from criba_intake.providers.fake import FakeModelProvider


def test_fake_is_deterministic() -> None:
    data_dir = Path(__file__).resolve().parents[2] / "data" / "fs1"
    provider = FakeModelProvider(data_dir, chunk_delay_seconds=0)
    pdf = (data_dir / "cv-sintetico-diana-ortiz.pdf").read_bytes()

    first = asyncio.run(provider.extract_profile(pdf))
    second = asyncio.run(provider.extract_profile(pdf))

    assert first == second
    assert first.full_name == "Diana Ortiz"
