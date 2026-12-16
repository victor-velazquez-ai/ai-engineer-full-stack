"""Prepara y captura las demos locales y reproducibles de FS4."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KNOWN_DEMO_NAMES = (
    "origin.git",
    "source",
    "sofia",
    "marcus",
    "agent",
    "check-final",
    "check-solution",
    "_pytest",
)


def neutral_environment() -> dict[str, str]:
    environment = dict(os.environ)
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": "NUL" if os.name == "nt" else "/dev/null",
            "GIT_CONFIG_SYSTEM": "NUL" if os.name == "nt" else "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
            "HOME": "C:\\curso-git",
            "XDG_CONFIG_HOME": "C:\\curso-git\\.config",
            "PYTHONUTF8": "1",
            "PYTEST_ADDOPTS": "-p no:cacheprovider --basetemp=C:\\curso-git\\_pytest",
        }
    )
    environment.pop("UV_PYTHON", None)
    return environment


BASE_ENV = neutral_environment()


def run_raw(
    arguments: list[str],
    cwd: Path,
    *,
    check: bool = True,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        arguments,
        cwd=cwd,
        env=environment or BASE_ENV,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if check and result.returncode:
        raise RuntimeError(f"Falló ({result.returncode}): {' '.join(arguments)}\n{result.stdout}")
    return result


def git(cwd: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run_raw(["git", *arguments], cwd, check=check)


def safe_remove_demo_children(demo_root: Path) -> None:
    root = demo_root.resolve()
    if root.name.lower() != "curso-git":
        raise SystemExit(f"La demo sólo limpia una carpeta llamada curso-git: {root}")
    root.mkdir(parents=True, exist_ok=True)
    archive: Path | None = None
    for name in KNOWN_DEMO_NAMES:
        target = (root / name).resolve()
        if target.parent != root:
            raise SystemExit(f"Destino fuera de la demo: {target}")
        if target.exists():
            if archive is None:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                archive = root / f"_previous-{stamp}"
                archive.mkdir()
            shutil.move(str(target), str(archive / name))


def prepare(demo_root: Path, capture: "Capture | None" = None) -> None:
    demo_root = demo_root.resolve()
    safe_remove_demo_children(demo_root)
    source = demo_root / "source"
    origin = demo_root / "origin.git"
    sofia = demo_root / "sofia"
    marcus = demo_root / "marcus"

    run_raw(["git", "clone", "--no-local", str(ROOT), str(source)], demo_root)
    git(source, "config", "user.name", "Preparador FS4")
    git(source, "config", "user.email", "preparador@criba.example")
    init_arguments = ["git", "init", "--bare", "--initial-branch=main", str(origin)]
    if capture:
        capture.execute(
            f"git init --bare --initial-branch=main {origin}", init_arguments, demo_root
        )
    else:
        run_raw(init_arguments, demo_root)
    git(source, "remote", "set-url", "origin", str(origin))
    git(source, "push", "-u", "origin", "main")
    git(source, "push", "origin", "--tags")
    for destination in (sofia, marcus):
        clone_arguments = ["git", "clone", str(origin), str(destination)]
        if capture:
            capture.execute(f"git clone {origin} {destination}", clone_arguments, demo_root)
        else:
            run_raw(clone_arguments, demo_root)
    git(sofia, "config", "user.name", "Sofia")
    git(sofia, "config", "user.email", "sofia@criba.example")
    git(marcus, "config", "user.name", "Marcus")
    git(marcus, "config", "user.email", "marcus@criba.example")
    print(f"Demo preparada en {demo_root}")


@dataclass
class Capture:
    lesson: str
    scenario: str
    out: Path
    started: float = field(default_factory=time.monotonic)
    commands: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    exit_codes: list[int] = field(default_factory=list)
    key_values: dict[str, object] = field(default_factory=dict)

    def execute(
        self,
        display: str,
        arguments: list[str],
        cwd: Path,
        *,
        check: bool = True,
        environment: dict[str, str] | None = None,
        include: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        before = time.monotonic()
        result = run_raw(arguments, cwd, check=False, environment=environment)
        elapsed = time.monotonic() - before
        self.commands.append(f"{cwd}> {display}")
        self.exit_codes.append(result.returncode)
        if include:
            output = result.stdout.rstrip()
            if output:
                self.outputs.append(output)
        self.key_values.setdefault("commandSeconds", []).append(round(elapsed, 3))
        if check and result.returncode:
            raise RuntimeError(f"Falló ({result.returncode}): {display}\n{result.stdout}")
        return result

    def git(self, cwd: Path, *arguments: str, check: bool = True, include: bool = True):
        display = "git " + " ".join(arguments)
        return self.execute(display, ["git", *arguments], cwd, check=check, include=include)

    def write_exact(self, name: str, text: str, selection: str = "salida completa") -> None:
        lines = text.rstrip().splitlines()
        if len(lines) > 40:
            lines = lines[:20] + lines[-20:]
            selection = "primeras 20 y últimas 20 líneas de la salida real"
        (self.out / name).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        self.key_values.setdefault("selections", {})[name] = selection

    def finish(self, repo: Path, extra: dict[str, object] | None = None) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        stdout = "\n".join(self.outputs).rstrip()
        self.write_exact("stdout.txt", stdout)
        (self.out / "stdout.ansi").write_text(
            (self.out / "stdout.txt").read_text(encoding="utf-8"), encoding="utf-8"
        )
        (self.out / "command.txt").write_text("\n".join(self.commands) + "\n", encoding="utf-8")
        versions = {
            "git": git(repo, "--version").stdout.strip(),
            "python": run_raw([sys.executable, "--version"], repo).stdout.strip(),
            "alembic": run_raw([sys.executable, "-m", "alembic", "--version"], repo).stdout.strip(),
            "postgres": None,
        }
        commit = git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
        payload: dict[str, object] = {
            "lesson": self.lesson,
            "scenario": self.scenario,
            "capturedAtUtc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "versions": versions,
            "repoCommit": commit,
            "durationSeconds": round(time.monotonic() - self.started, 3),
            "exitCodes": self.exit_codes,
            "postgres": False,
            "externalCalls": 0,
            "keyValues": self.key_values,
        }
        if extra:
            payload.update(extra)
        (self.out / "run.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def python_env(repo: Path) -> dict[str, str]:
    environment = dict(BASE_ENV)
    environment["PYTHONPATH"] = os.pathsep.join((str(repo / "src"), str(repo)))
    environment.setdefault(
        "CRIBA_DATABASE_URL",
        "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba",
    )
    return environment


def replace_anchor(path: Path, addition: str) -> None:
    source = path.read_text(encoding="utf-8")
    anchor = '    "tests-green",\n'
    if source.count(anchor) != 1:
        raise RuntimeError(f"Ancla inesperada en {path}")
    path.write_text(source.replace(anchor, anchor + f'    "{addition}",\n'), encoding="utf-8")


def capture_team_flow(demo_root: Path, out: Path) -> None:
    sofia, marcus = demo_root / "sofia", demo_root / "marcus"
    cap = Capture("git-1-1", "team-flow", out)
    prepare(demo_root, cap)
    cap.git(sofia, "status", "--short", "--branch")
    cap.git(sofia, "switch", "-c", "feature/candidate-source")
    candidate = sofia / "data" / "fs4" / "candidate-source.md"
    candidate.write_text("Canal de origen: referencia interna (caso ficticio).\n", encoding="utf-8")
    cap.git(sofia, "add", "data/fs4/candidate-source.md")
    cap.git(sofia, "commit", "-m", "feat(candidatos): registra canal de origen")
    cap.git(sofia, "push", "-u", "origin", "feature/candidate-source")
    cap.git(marcus, "fetch", "origin")
    cap.git(marcus, "branch", "--all", "--verbose")
    graph = cap.git(marcus, "log", "--graph", "--oneline", "--decorate", "--all", "-8")
    cap.key_values["publishedBranch"] = "feature/candidate-source"
    cap.key_values["graphTip"] = graph.stdout.splitlines()[0] if graph.stdout else ""
    cap.finish(sofia)


MIGRATION_SOURCE = '''"""Añade el canal de origen del candidato."""\n\nfrom alembic import op\nimport sqlalchemy as sa\n\nrevision = "0005_source_channel"\ndown_revision = "0004_interview_notes"\nbranch_labels = None\ndepends_on = None\n\ndef upgrade() -> None:\n    op.add_column("candidates", sa.Column("source_channel", sa.Text(), nullable=True))\n\ndef downgrade() -> None:\n    op.drop_column("candidates", "source_channel")\n'''
MIGRATION_REVIEW = '''"""Añade la cola de revisión."""\n\nfrom alembic import op\nimport sqlalchemy as sa\n\nrevision = "0006_review_queue"\ndown_revision = "0004_interview_notes"\nbranch_labels = None\ndepends_on = None\n\ndef upgrade() -> None:\n    op.add_column("applications", sa.Column("review_queue", sa.Text(), nullable=True))\n\ndef downgrade() -> None:\n    op.drop_column("applications", "review_queue")\n'''


def capture_conflicts(demo_root: Path, out: Path) -> None:
    sofia, marcus = demo_root / "sofia", demo_root / "marcus"
    cap = Capture("git-1-2", "conflicts", out)
    cap.git(sofia, "switch", "main")
    cap.git(sofia, "merge", "--ff-only", "feature/candidate-source")
    cap.git(sofia, "push", "origin", "main")
    cap.git(marcus, "switch", "main")
    cap.git(marcus, "pull", "--ff-only")

    cap.git(sofia, "switch", "-c", "feature/source-channel")
    replace_anchor(sofia / "src" / "criba_intake" / "review_checks.py", "source-channel")
    (sofia / "migrations" / "versions" / "0005_source_channel.py").write_text(MIGRATION_SOURCE, encoding="utf-8")
    cap.git(sofia, "add", "src/criba_intake/review_checks.py", "migrations/versions/0005_source_channel.py")
    cap.git(sofia, "commit", "-m", "feat(candidatos): añade canal de origen")
    cap.git(sofia, "push", "-u", "origin", "feature/source-channel")

    cap.git(marcus, "switch", "-c", "feature/review-queue")
    replace_anchor(marcus / "src" / "criba_intake" / "review_checks.py", "review-queue")
    (marcus / "migrations" / "versions" / "0006_review_queue.py").write_text(MIGRATION_REVIEW, encoding="utf-8")
    cap.git(marcus, "add", "src/criba_intake/review_checks.py", "migrations/versions/0006_review_queue.py")
    cap.git(marcus, "commit", "-m", "feat(revision): añade cola de revisión")
    cap.git(marcus, "push", "-u", "origin", "feature/review-queue")

    cap.git(sofia, "fetch", "origin")
    merge = cap.git(sofia, "merge", "--no-ff", "origin/feature/review-queue", check=False)
    if merge.returncode == 0:
        raise RuntimeError("La demo esperaba un conflicto textual")
    conflict_path = sofia / "src" / "criba_intake" / "review_checks.py"
    conflict = conflict_path.read_text(encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    (out / "review_checks-conflict.py").write_text(conflict, encoding="utf-8")
    resolved = conflict.split("<<<<<<< HEAD\n", 1)[0] + '''    "source-channel",\n    "review-queue",\n''' + conflict.split(">>>>>>> origin/feature/review-queue\n", 1)[1]
    conflict_path.write_text(resolved, encoding="utf-8")
    (out / "review_checks-resolved.py").write_text(resolved, encoding="utf-8")
    cap.git(sofia, "add", "src/criba_intake/review_checks.py")
    cap.git(sofia, "commit", "-m", "merge(equipo): conserva origen y cola de revisión")
    cap.git(sofia, "log", "--graph", "--oneline", "--decorate", "--all", "-10")

    env = python_env(sofia)
    heads = cap.execute("alembic heads", [sys.executable, "-m", "alembic", "heads"], sofia, environment=env)
    upgrade_error = cap.execute(
        "alembic upgrade head --sql",
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        sofia,
        check=False,
        environment=env,
    )
    merge_heads = cap.execute(
        'alembic merge heads -m "une migraciones de equipo" --rev-id 0007_merge_heads',
        [sys.executable, "-m", "alembic", "merge", "heads", "-m", "une migraciones de equipo", "--rev-id", "0007_merge_heads"],
        sofia,
        environment=env,
    )
    merge_revisions = list((sofia / "migrations" / "versions").glob("0007_merge_heads*.py"))
    if len(merge_revisions) != 1:
        raise RuntimeError(f"Revisión merge inesperada: {merge_revisions}")
    merge_source = merge_revisions[0].read_text(encoding="utf-8")
    merge_revisions[0].write_text(merge_source.rstrip() + "\n", encoding="utf-8")
    merge_relative = merge_revisions[0].relative_to(sofia).as_posix()
    cap.git(sofia, "add", merge_relative)
    cap.git(sofia, "commit", "-m", "fix(migraciones): une las dos cabezas")
    one_head = cap.execute("alembic heads", [sys.executable, "-m", "alembic", "heads"], sofia, environment=env)
    green = cap.execute(
        "alembic upgrade head --sql",
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        sofia,
        environment=env,
        include=False,
    )
    cap.write_exact("alembic-two-heads.txt", heads.stdout)
    cap.write_exact("alembic-upgrade-error.txt", upgrade_error.stdout)
    cap.write_exact("alembic-merge.txt", merge_heads.stdout)
    cap.write_exact("alembic-green.txt", one_head.stdout + green.stdout)
    cap.key_values.update(
        {
            "twoHeads": ["0005_source_channel", "0006_review_queue"],
            "ambiguousUpgradeExit": upgrade_error.returncode,
            "mergedHead": "0007_merge_heads",
            "offlineMode": True,
        }
    )
    cap.finish(sofia)


def capture_review(demo_root: Path, out: Path) -> None:
    sofia = demo_root / "sofia"
    cap = Capture("git-1-3", "review", out)
    cap.git(sofia, "diff", "--stat", "main...HEAD")
    cap.git(sofia, "diff", "--check", "main...HEAD")
    cap.git(sofia, "log", "--oneline", "main..HEAD")
    tests = cap.execute(
        "python -m pytest tests/challenge/test_fs10_challenge.py -q",
        [sys.executable, "-m", "pytest", "tests/challenge/test_fs10_challenge.py", "-q"],
        sofia,
        environment=python_env(sofia),
    )
    cap.key_values.update({"reviewDecision": "request changes antes de la evidencia; approve tras verde", "tests": tests.stdout.strip().splitlines()[-1]})
    cap.finish(sofia, {"simulation": ["vista de PR", "comentarios", "decisión de review"]})


def capture_secret_history(demo_root: Path, out: Path) -> None:
    marcus = demo_root / "marcus"
    key_line = os.environ.get("FS4_DEMO_KEY_LINE")
    if not key_line or not key_line.startswith("CRIBA_DEMO_KEY="):
        raise SystemExit("Define FS4_DEMO_KEY_LINE con la clave falsa aprobada.")
    cap = Capture("git-2-1", "secret-history", out)
    cap.git(marcus, "switch", "main")
    cap.git(marcus, "pull", "--ff-only")
    cap.git(marcus, "switch", "-c", "incident/demo-key")
    (marcus / "demo.env").write_text(key_line + "\n", encoding="utf-8")
    cap.git(marcus, "add", "demo.env")
    cap.git(marcus, "commit", "-m", "chore(demo): añade configuración temporal")
    (marcus / "demo.env").unlink()
    cap.git(marcus, "add", "-u", "demo.env")
    cap.git(marcus, "commit", "-m", "fix(seguridad): retira la clave de demostración")
    history = cap.git(marcus, "log", "-p", "--all", "--", "demo.env")
    cap.key_values.update({"historyStillContainsKey": key_line in history.stdout, "responseOrder": ["rotar o revocar", "contener", "limpiar", "documentar"]})
    cap.finish(marcus, {"simulation": ["ruleset", "alerta de secreto"]})


def capture_release(demo_root: Path, out: Path) -> None:
    sofia = demo_root / "sofia"
    cap = Capture("git-2-2", "release", out)
    cap.git(sofia, "tag", "-a", "v1.1.0", "-m", "Criba Intake 1.1.0: flujo de revisión")
    cap.git(sofia, "push", "origin", "v1.1.0")
    shown = cap.git(sofia, "show", "--no-patch", "--decorate", "v1.1.0")
    cap.key_values.update({"tag": "v1.1.0", "semverReason": "funcionalidad compatible", "annotated": "tagger:" in shown.stdout.lower()})
    cap.finish(sofia, {"simulation": ["GitHub release"]})


def capture_worktree_challenge(demo_root: Path, out: Path) -> None:
    sofia, source, agent = demo_root / "sofia", demo_root / "source", demo_root / "agent"
    cap = Capture("git-2-3", "worktree-challenge", out)
    cap.git(sofia, "worktree", "add", "-b", "agent/fs4-review", str(agent), "HEAD")
    cap.git(sofia, "worktree", "list")
    guide = agent / "docs" / "revision-fs4.md"
    guide.write_text(
        "# Revisión FS4\n\n- Leer alcance y diff.\n- Exigir aislamiento, pruebas y cero secretos.\n- No aprobar el propio cambio.\n",
        encoding="utf-8",
    )
    body = agent / "docs" / "pr-codex.md"
    body.write_text(
        "## Resumen\n\nAñade una lista breve para revisar cambios de FS4.\n\n"
        "## Riesgo y alcance\n\nSólo documentación; no cambia código ni migraciones.\n\n"
        "## Pruebas y evidencia\n\n`git diff --check` termina sin salida.\n\n"
        "## Checklist\n\n- [x] Conserva aislamiento por tenant.\n- [x] No incluye secretos.\n"
        "- [x] La prueba relevante pasa.\n- [x] El cambio está enfocado.\n",
        encoding="utf-8",
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "pr-codex.md").write_text(body.read_text(encoding="utf-8"), encoding="utf-8")
    cap.git(agent, "add", "docs/revision-fs4.md", "docs/pr-codex.md")
    cap.execute(
        'git -c user.name=Codex -c user.email=codex@criba.example commit -m "docs(review): añade guía breve de revisión"',
        ["git", "-c", "user.name=Codex", "-c", "user.email=codex@criba.example", "commit", "-m", "docs(review): añade guía breve de revisión"],
        agent,
    )
    cap.git(agent, "show", "--stat", "--oneline", "HEAD")
    cap.git(agent, "diff", "--check", "HEAD^")

    check_final = demo_root / "check-final"
    check_solution = demo_root / "check-solution"
    cap.git(source, "worktree", "add", "--detach", str(check_final), "fs4-final", include=False)
    red = cap.execute(
        "python scripts/check.py --solo-reto",
        [sys.executable, "scripts/check.py", "--solo-reto"],
        check_final,
        check=False,
        environment=python_env(check_final),
        include=False,
    )
    cap.git(source, "worktree", "add", "--detach", str(check_solution), "fs4-reto-solucion", include=False)
    green = cap.execute(
        "python scripts/check.py --solo-reto",
        [sys.executable, "scripts/check.py", "--solo-reto"],
        check_solution,
        environment=python_env(check_solution),
        include=False,
    )
    cap.write_exact("check-fs4-final.txt", red.stdout)
    cap.write_exact("check-fs4-solucion.txt", green.stdout)
    cap.outputs.extend((red.stdout.rstrip(), green.stdout.rstrip()))
    cap.key_values.update(
        {
            "agentAuthor": "Codex <codex@criba.example>",
            "fs4FinalExit": red.returncode,
            "fs4SolutionExit": green.returncode,
            "mutantsKilled": ["sin-aislamiento", "sin-secretos", "descripcion-vacia"],
        }
    )
    cap.finish(agent, {"simulation": ["cuerpo mostrado como propuesta de PR; no se escribe en GitHub"]})


SCENARIOS = {
    "team-flow": capture_team_flow,
    "conflicts": capture_conflicts,
    "review": capture_review,
    "secret-history": capture_secret_history,
    "release": capture_release,
    "worktree-challenge": capture_worktree_challenge,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("--demo-root", type=Path, required=True)
    capture_parser = subparsers.add_parser("capture")
    capture_parser.add_argument("--scenario", choices=SCENARIOS, required=True)
    capture_parser.add_argument("--demo-root", type=Path, required=True)
    capture_parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.action == "prepare":
        prepare(arguments.demo_root)
        return
    arguments.out.mkdir(parents=True, exist_ok=True)
    SCENARIOS[arguments.scenario](arguments.demo_root.resolve(), arguments.out.resolve())


if __name__ == "__main__":
    main()
