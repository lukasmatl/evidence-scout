import json
from pathlib import Path

import pytest

from ai_factory.equip import evaluate
from ai_factory.equip.install_skills import install_skills


def files(root):
    return {
        p.relative_to(root): (p.read_bytes(), p.stat().st_mode & 0o777)
        for p in root.rglob("*")
        if p.is_file()
    }


@pytest.mark.parametrize(
    "event", ["success", "scan", "rename", "bytes", "mode", "link", "collision"]
)
def test_publication(tmp_path, monkeypatch, event):
    monkeypatch.setenv("HOME", str(tmp_path))
    destination = tmp_path / ".agents/skills"
    destination.mkdir(parents=True)
    lock = tmp_path / "factory.lock"
    lock.write_bytes(b"prior")
    scanned = {}
    calls = []

    def scan(root, candidates, **kwargs):
        for candidate in candidates:
            scanned[candidate.skill.name] = files(candidate.skill)
        if event == "scan":
            existing.write_bytes(b"edit")
        (root / "summary.json").write_text(
            json.dumps(
                dict(
                    decision="pass",
                    targets=[
                        dict(
                            targetId=name,
                            origin=name,
                            decision="pass",
                            installationAllowed=True,
                        )
                        for name in scanned
                    ],
                )
            )
        )
        (root / "findings.json").write_text(
            json.dumps(dict(targets=dict.fromkeys(scanned, [])))
        )
        return root

    monkeypatch.setattr(evaluate, "evaluate_staged", scan)
    options = dict(
        scope="project", workspace=tmp_path, pack="engineering", evaluate=True
    )
    if event == "scan":
        from ai_factory.equip.pack_images import resolve_pack

        name, image = next(iter(resolve_pack("engineering").items()))
        for key, data in image.items():
            existing = destination / name / key
            existing.parent.mkdir(parents=True, exist_ok=True)
            existing.write_bytes(data)

    rename = Path.rename

    def publish(source, target):
        if target.parent == destination:
            calls.append(source.name)
            if len(calls) == 2 and event == "rename":
                raise OSError("second rename")
            if len(calls) == 1:
                second = source.parent / list(scanned)[1]
                path = second / "SKILL.md"
                if event == "bytes":
                    path.write_bytes(b"changed")
                if event == "mode":
                    path.chmod(0o755)
                if event == "link":
                    path.unlink()
                    path.symlink_to(lock)
                if event == "collision":
                    (destination / second.name).mkdir()
        return rename(source, target)

    monkeypatch.setattr(Path, "rename", publish)
    errors, result = install_skills(options)
    assert lock.read_bytes() == b"prior"
    if event == "success":
        assert not errors and result["skills"] == list(scanned)
        assert {p.name: files(p) for p in destination.iterdir()} == scanned
    else:
        assert errors and result is None
        if event == "scan":
            assert existing.read_bytes() == b"edit"
        elif event == "collision":
            assert list(destination.iterdir()) == [destination / list(scanned)[1]]
        else:
            assert len(calls) == (2 if event == "rename" else 1)
            assert not list(destination.iterdir())
