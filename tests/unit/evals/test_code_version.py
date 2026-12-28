import subprocess
from pathlib import Path

from agent_platform.evals.__main__ import code_version


def git(folder: Path, *arguments: str) -> str:
    who = ("-c", "user.name=T", "-c", "user.email=t@example.com")
    done = subprocess.run(  # noqa: S603
        ["git", *who, *arguments],  # noqa: S607
        cwd=folder,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_the_code_version_says_when_the_code_was_changed(tmp_path: Path) -> None:
    code = tmp_path / "src"
    code.mkdir()
    (code / "a.py").write_text("x = 1\n", encoding="utf-8")
    (code / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "first")
    commit = git(tmp_path, "rev-parse", "--short", "HEAD")

    assert code_version(code) == commit
    # Saved results land beside the code, and they aren't part of it. Nor is what Git ignores.
    (tmp_path / "result.json").touch()
    (code / "a.pyc").touch()
    assert code_version(code) == commit
    (code / "new.py").touch()
    assert code_version(code) == f"{commit}-dirty"
    (code / "a.py").write_text("x = 2\n", encoding="utf-8")
    assert code_version(code) == f"{commit}-dirty"
    (code / "new.py").unlink()
    assert code_version(code) == f"{commit}-dirty"
