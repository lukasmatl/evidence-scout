import hashlib
import sys
from pathlib import Path

import pytest

from ai_factory.equip.evaluate import resolve_targets
from ai_factory.evaluation.skillevaluator import (
    REPORT_LIMIT,
    Inventory,
    collect_report,
    validate,
)
from ai_factory.evaluation.snapshot import stage

NAME = "skillevaluator-output-20270101120000123456-abcdef123456.json"
VALID = Path(__file__).with_name("fixtures") / "valid.json"


def test_selection(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    stale = tmp_path / NAME
    stale.write_bytes(VALID.read_bytes())
    (output / "other.json").touch()
    assert collect_report(output) is None
    target = output / NAME
    target.symlink_to(stale)
    assert collect_report(output) is None
    target.unlink()
    target.hardlink_to(stale)
    assert collect_report(output) is None
    target.unlink()
    target.write_bytes(stale.read_bytes())
    (output / NAME.replace("abcdef", "123456")).touch()
    assert collect_report(output) is None


def test_limit(tmp_path):
    raw = VALID.read_bytes().ljust(REPORT_LIMIT)
    target = tmp_path / NAME
    target.write_bytes(raw)
    report = collect_report(tmp_path)
    assert report.original == raw
    assert report.sha256 == hashlib.sha256(raw).hexdigest()
    target.write_bytes(raw + b" ")
    assert collect_report(tmp_path) is None


@pytest.mark.parametrize(
    "extra", [b"\xff", b'"version":"1.5.0",', b'"x":NaN,', b'"x":1e999,']
)
def test_invalid(tmp_path, extra):
    (tmp_path / NAME).write_bytes(b"{" + extra + VALID.read_bytes()[1:])
    assert collect_report(tmp_path) is None


@pytest.mark.parametrize(
    "raw", [b"{", b"{}", VALID.read_bytes().replace(b"1.5.0", b"2.0.0")]
)
def test_incompatible(tmp_path, raw):
    (tmp_path / NAME).write_bytes(raw)
    assert collect_report(tmp_path) is None


@pytest.mark.parametrize("code", [0, 1, 42])
def test_exit(tmp_path, monkeypatch, code):
    monkeypatch.setenv("HOME", str(tmp_path))
    binary = tmp_path / "fake"
    fixture = VALID.with_name("invalid.json")
    binary.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
if {code}:
    (Path(sys.argv[-1]) / "{NAME}").write_bytes(Path({str(fixture)!r}).read_bytes())
sys.exit({code})
""")
    binary.chmod(0o700)
    source = tmp_path / "sample"
    source.mkdir()
    (source / "SKILL.md").touch()
    with stage(resolve_targets(tmp_path, path=source)[0], tmp_path) as staged:
        result = validate(Inventory(binary, "/bin", ()), staged)
    assert result.returncode == code
    assert result.finding_exit is (code == 1)
    if code:
        assert result.report.original == fixture.read_bytes()
        assert result.report.data["overall_status"] == "failed"
    else:
        assert result.report is None
