from pathlib import Path

from scripts.generate_fs8_raw import generate


def test_generador_es_determinista_y_rotula_sinteticos(tmp_path: Path) -> None:
    first = generate(tmp_path / "first")
    second = generate(tmp_path / "second")

    assert [path.read_bytes() for path in first] == [path.read_bytes() for path in second]
    assert sum(path.read_text(encoding="utf-8").count("\n") for path in first) == 24
    assert all("DATOS SINTÉTICOS" in path.read_text(encoding="utf-8") for path in first)
