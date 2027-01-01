import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/check_evidence_scout_comments.py"


@pytest.mark.parametrize(
    ("source", "status"),
    [
        (b'"""# doc"""\nx = "#"\n', 0),
        (b"# note\nx = 1  # noqa\n", 1),
        (b"x = (", 1),
        (b"\xff", 1),
    ],
)
def test_comments(tmp_path, source, status):
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "src/ai_factory").mkdir(parents=True)
    target = tmp_path / "tests/ai_factory/nested/example.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(source)
    result = subprocess.run(
        [sys.executable, "-I", SCRIPT],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == status
    if status:
        assert str(target.relative_to(tmp_path)) in result.stderr
    if source.startswith(b"#"):
        assert "example.py:1:1: comment" in result.stderr
        assert "example.py:2:8: comment" in result.stderr


def test_all_packages(tmp_path):
    targets = []
    for package in (
        "ai_factory",
        "code_scout",
        "review_scout",
        "scout_runner",
        "scout_core",
    ):
        for root in ("src", "tests"):
            target = Path(root) / package / "nested/example.py"
            (tmp_path / target).parent.mkdir(parents=True)
            (tmp_path / target).write_text("value = 1  # note\n")
            targets.append(target)
    result = subprocess.run(
        [sys.executable, "-I", SCRIPT], cwd=tmp_path, capture_output=True, text=True
    )
    assert result.returncode == 1
    assert sorted(result.stderr.splitlines()) == sorted(
        f"{target}:1:12: comment" for target in targets
    )
