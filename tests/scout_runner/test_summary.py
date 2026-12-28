import json

import pytest

from scout_runner.stories import summarize_prd


@pytest.mark.parametrize("mode", ["mixed", "passed", "invalid"])
def test_summary(tmp_path, monkeypatch, mode):
    monkeypatch.chdir(tmp_path)
    rows = [
        dict(id=key, title=key, description="task", priority=1,
             acceptanceCriteria=["check"], passes=key == "A" or mode == "passed")
        for key in "ABC"
    ]
    rows[1]["dependsOn"] = ["missing" if mode == "invalid" else "C"]
    source = json.dumps(dict(name="plan", userStories=rows))
    path = tmp_path / "prd.json"
    path.write_text(source)
    if mode == "invalid":
        with pytest.raises(ValueError):
            summarize_prd(path)
    else:
        targets = [
            dict(id=key, title=key, criteria=[dict(index=0, text="check")])
            for key in ("BC" if mode == "mixed" else "")
        ]
        assert summarize_prd(path) == dict(
            total=3, passed=3-len(targets), open=len(targets), open_stories=targets
        )
    assert path.read_text() == source
    assert list(tmp_path.iterdir()) == [path]
