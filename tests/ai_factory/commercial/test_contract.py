import json
import sys

from ai_factory.skills.skill_tools import main


def test_contract(tmp_path, monkeypatch, capsys):
    path = tmp_path / "input.json"
    data = dict(
        schemaVersion=1,
        accountId="a",
        runId="r",
        offerId="demo",
        payload={"notes": "secret-note"},
    )

    def run(code, filename=path):
        path.write_text(json.dumps(data))
        monkeypatch.setattr(
            sys,
            "argv",
            ["tools", "commercial", "validate", "--run-id", "r", str(filename)],
        )
        assert main() == code
        output = capsys.readouterr()
        assert not output.err and "secret" not in output.out
        return json.loads(output.out)

    first = run(0)
    assert first["computed"]["source"] is None
    data["payload"]["source"] = None
    assert run(0) == first
    data["payload"]["notes"] = "changed"
    assert run(0)["fingerprint"] != first["fingerprint"]
    assert run(1, tmp_path / ".." / path.parent.name / path.name)["errors"]
    for key, value in [
        ("runId", "other"),
        ("accountId", "../secret"),
        ("schemaVersion", True),
        ("offerId", 1),
        ("payload", {"notes": []}),
    ]:
        original = data[key]
        data[key] = value
        assert run(1)["errors"]
        data[key] = original
    data["payload"] = {}
    assert run(1)["missingFields"] == ["payload.notes"]
